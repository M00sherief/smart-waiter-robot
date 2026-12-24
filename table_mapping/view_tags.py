#!/usr/bin/env python3
import cv2
import rclpy
from cv_bridge import CvBridge
from rclpy.node import Node
from sensor_msgs.msg import Image

aruco = cv2.aruco
_dict = aruco.getPredefinedDictionary(aruco.DICT_4X4_50)
if hasattr(aruco, "ArucoDetector"):
    _det = aruco.ArucoDetector(_dict, aruco.DetectorParameters())
    detect = lambda g: _det.detectMarkers(g)
else:
    _par = aruco.DetectorParameters_create()
    detect = lambda g: aruco.detectMarkers(g, _dict, parameters=_par)


class Viewer(Node):
    def __init__(self):
        super().__init__("view_tags")
        self.bridge = CvBridge()
        self.create_subscription(Image, "/image_raw", self.on_image, 1)

    def on_image(self, msg):
        frame = self.bridge.imgmsg_to_cv2(msg, "bgr8")
        corners, ids, _ = detect(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
        if ids is not None:
            aruco.drawDetectedMarkers(frame, corners, ids)
        cv2.imshow("camera (q to quit)", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            raise SystemExit


rclpy.init()
try:
    rclpy.spin(Viewer())
except (KeyboardInterrupt, SystemExit):
    pass
cv2.destroyAllWindows()
