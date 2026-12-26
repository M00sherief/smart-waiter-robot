#!/usr/bin/env python3
"""Detect ArUco tags, average them on the map, write tables.yaml."""
import math
from collections import defaultdict, deque

import cv2
import numpy as np
import yaml
import rclpy
import tf2_ros
from cv_bridge import CvBridge
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import Image

# ---------------- settings ----------------
IMAGE_TOPIC = "/image_raw"
CAMERA_FRAME = "camera_optical_link"
MAP_FRAME = "map"
OUT_FILE = "tables.yaml"

TAG_SIZE = 0.065                  # m, black square only
ARUCO_DICT = cv2.aruco.DICT_4X4_50
MAX_DIST = 1.5                    # m, ignore tags farther than this (6.5 cm tag is small)
MAX_VIEW_ANGLE_DEG = 60           # ignore tags seen too from the side
MIN_SAMPLES = 15                  # detections needed before a table is saved

TABLE_DEPTH = 0.60                # m, size perpendicular to the tag edge
TABLE_WIDTH = 0.70                # m, size along the tag edge
TAG_INSET = 0.0                   # m, how far the tag stands inside the table edge
ROBOT_FRONT = 0.50                # m, base_link to the front of the robot
GAP = 0.15                        # m, space left between the nose and the table
STANDOFF = ROBOT_FRONT + GAP      # base_link distance from the table edge

K = np.array([[455.32927254142749, 0.0, 318.59232796251104],
              [0.0, 458.8454274725878, 242.52575852384851],
              [0.0, 0.0, 1.0]])
D = np.array([0.1835038729657224, -0.20945686416285264,
              0.00095286028224421675, 0.0039578343829818619, 0.0])
# ------------------------------------------

s = TAG_SIZE / 2
OBJ = np.array([[-s, s, 0], [s, s, 0], [s, -s, 0], [-s, -s, 0]], dtype=np.float32)
COS_MAX = math.cos(math.radians(MAX_VIEW_ANGLE_DEG))

aruco = cv2.aruco
_dict = aruco.getPredefinedDictionary(ARUCO_DICT)
if hasattr(aruco, "ArucoDetector"):                      # OpenCV >= 4.7
    _det = aruco.ArucoDetector(_dict, aruco.DetectorParameters())
    detect = lambda g: _det.detectMarkers(g)
else:                                                    # OpenCV 4.6 (Ubuntu 24.04)
    _par = aruco.DetectorParameters_create()
    detect = lambda g: aruco.detectMarkers(g, _dict, parameters=_par)


def r3(a):
    return round(float(a), 3)


def tf_to_matrix(t):
    q, p = t.transform.rotation, t.transform.translation
    x, y, z, w = q.x, q.y, q.z, q.w
    M = np.eye(4)
    M[:3, :3] = [[1 - 2*(y*y + z*z), 2*(x*y - z*w), 2*(x*z + y*w)],
                 [2*(x*y + z*w), 1 - 2*(x*x + z*z), 2*(y*z - x*w)],
                 [2*(x*z - y*w), 2*(y*z + x*w), 1 - 2*(x*x + y*y)]]
    M[:3, 3] = [p.x, p.y, p.z]
    return M


def build_table(pos, n, count):
    """pos = tag xy on the map, n = unit vector pointing out of the table."""
    center = pos - n * (TABLE_DEPTH / 2 - TAG_INSET)
    v = np.array([-n[1], n[0]])
    sides = [("tag_side", n, TABLE_DEPTH / 2),
             ("side_1", v, TABLE_WIDTH / 2),
             ("side_2", -v, TABLE_WIDTH / 2)]
    points = []
    for name, d, half in sides:
        p = center + d * (half + STANDOFF)
        face = math.atan2(center[1] - p[1], center[0] - p[0])   # nose looks at the center
        points.append({"side": name, "x": r3(p[0]), "y": r3(p[1]), "yaw": r3(face)})
    return {
        "center": {"x": r3(center[0]), "y": r3(center[1])},
        "yaw": r3(math.atan2(n[1], n[0])),        # direction pointing out of the tag side
        "size": {"depth": TABLE_DEPTH, "width": TABLE_WIDTH},
        "standoff": STANDOFF,
        "serving_points": points,
        "samples": count,
    }


class TableMapper(Node):
    def __init__(self):
        super().__init__("table_mapper")
        self.bridge = CvBridge()
        self.buf = tf2_ros.Buffer()
        tf2_ros.TransformListener(self.buf, self, spin_thread=True)
        self.samples = defaultdict(lambda: deque(maxlen=300))
        self.create_subscription(Image, IMAGE_TOPIC, self.on_image, 1)
        self.create_timer(3.0, self.save)

    def on_image(self, msg):
        gray = cv2.cvtColor(self.bridge.imgmsg_to_cv2(msg, "bgr8"), cv2.COLOR_BGR2GRAY)
        corners, ids, _ = detect(gray)
        if ids is None:
            return
        try:
            tf = self.buf.lookup_transform(MAP_FRAME, CAMERA_FRAME,
                                           Time.from_msg(msg.header.stamp),
                                           timeout=Duration(seconds=0.05))
        except Exception:
            return
        T_map_cam = tf_to_matrix(tf)

        for c, tid in zip(corners, ids.flatten()):
            ok, rvec, tvec = cv2.solvePnP(OBJ, c.reshape(4, 2).astype(np.float32), K, D,
                                          flags=cv2.SOLVEPNP_IPPE_SQUARE)
            if not ok:
                continue
            t = tvec.reshape(3)
            dist = float(np.linalg.norm(t))
            R, _ = cv2.Rodrigues(rvec)
            if dist > MAX_DIST or R[:, 2] @ (-t / dist) < COS_MAX:
                continue
            T_cam_tag = np.eye(4)
            T_cam_tag[:3, :3], T_cam_tag[:3, 3] = R, t
            T = T_map_cam @ T_cam_tag
            pos = T[:2, 3]
            n = T[:2, 2]                              # tag's face direction, flat on the map
            L = np.linalg.norm(n)
            if L < 0.3:                               # tag not upright, skip
                continue
            n = n / L
            if n @ (T_map_cam[:2, 3] - pos) < 0:      # make sure it points toward the camera
                n = -n
            self.samples[int(tid)].append((pos[0], pos[1], n[0], n[1]))
            if len(self.samples[int(tid)]) == MIN_SAMPLES:
                self.get_logger().info(f"table {int(tid)} locked in")

    def save(self):
        tables = {}
        for tid, dq in self.samples.items():
            if len(dq) < MIN_SAMPLES:
                continue
            a = np.array(dq)
            pos = np.median(a[:, :2], axis=0)
            n = a[:, 2:].mean(axis=0)
            L = np.linalg.norm(n)
            if L < 0.5:
                continue
            tables[int(tid)] = build_table(pos, n / L, len(dq))
        if tables:
            with open(OUT_FILE, "w") as f:
                yaml.safe_dump({"tables": tables}, f, sort_keys=True)


def main():
    rclpy.init()
    node = TableMapper()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.save()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
