#!/usr/bin/env python3
"""Usage: python3 serve_table.py 3"""
import math
import sys
import time

import yaml
import rclpy
import rclpy.time
import tf2_ros
from geometry_msgs.msg import PoseStamped
from nav2_simple_commander.robot_navigator import BasicNavigator, TaskResult

TABLES_FILE = "tables.yaml"
RING_STEP_DEG = 20


def make_pose(nav, x, y, yaw):
    p = PoseStamped()
    p.header.frame_id = "map"
    p.header.stamp = nav.get_clock().now().to_msg()
    p.pose.position.x, p.pose.position.y = x, y
    p.pose.orientation.z, p.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
    return p


def ring_points(t, robot_xy):
    """Points all around the table (a rectangle grown by the standoff), nearest first."""
    cx, cy, yaw = t["center"]["x"], t["center"]["y"], t["yaw"]
    a = t["size"]["depth"] / 2 + t["standoff"]
    b = t["size"]["width"] / 2 + t["standoff"]
    pts = []
    for k in range(0, 360, RING_STEP_DEG):
        c, s = math.cos(math.radians(k)), math.sin(math.radians(k))
        r = min(a / abs(c) if abs(c) > 1e-6 else 1e9,
                b / abs(s) if abs(s) > 1e-6 else 1e9)
        du, dv = r * c, r * s                          # position in the table's own axes
        x = cx + du * math.cos(yaw) - dv * math.sin(yaw)
        y = cy + du * math.sin(yaw) + dv * math.cos(yaw)
        pts.append((x, y, math.atan2(cy - y, cx - x)))
    pts.sort(key=lambda p: math.hypot(p[0] - robot_xy[0], p[1] - robot_xy[1]))
    return pts


def main():
    table_id = int(sys.argv[1])
    with open(TABLES_FILE) as f:
        t = yaml.safe_load(f)["tables"][table_id]

    rclpy.init()
    nav = BasicNavigator()
    nav.waitUntilNav2Active()          # set the AMCL initial pose first

    buf = tf2_ros.Buffer()
    tf2_ros.TransformListener(buf, nav, spin_thread=True)
    time.sleep(1.0)
    try:
        tr = buf.lookup_transform("map", "base_footprint", rclpy.time.Time())
        robot_xy = (tr.transform.translation.x, tr.transform.translation.y)
    except Exception:
        robot_xy = (0.0, 0.0)

    candidates = [(p["x"], p["y"], p["yaw"], "serving point") for p in t["serving_points"]]
    candidates += [(x, y, yaw, "ring point") for x, y, yaw in ring_points(t, robot_xy)]

    for x, y, yaw, kind in candidates:
        print(f"table {table_id}: trying {kind} ({x:.2f}, {y:.2f}, {yaw:.2f})")
        nav.goToPose(make_pose(nav, x, y, yaw))
        while not nav.isTaskComplete():
            time.sleep(0.2)
        if nav.getResult() == TaskResult.SUCCEEDED:
            print("arrived")
            break
        print("failed, trying the next point")
    else:
        print(f"could not reach table {table_id} from any point")

    rclpy.shutdown()


if __name__ == "__main__":
    main()
