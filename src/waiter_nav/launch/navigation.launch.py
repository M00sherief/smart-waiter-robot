import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    nav_share = get_package_share_directory("waiter_nav")
    params_file = LaunchConfiguration("params_file")

    # Your robot publishes odometry here (no EKF)
    odom_remap = ("odom", "/diff_drive_controller/odom")

    controller = Node(
        package="nav2_controller",
        executable="controller_server",
        output="screen",
        parameters=[params_file],
        remappings=[odom_remap],
    )
    planner = Node(
        package="nav2_planner",
        executable="planner_server",
        name="planner_server",
        output="screen",
        parameters=[params_file],
    )
    behaviors = Node(
        package="nav2_behaviors",
        executable="behavior_server",
        name="behavior_server",
        output="screen",
        parameters=[params_file],
    )
    bt_navigator = Node(
        package="nav2_bt_navigator",
        executable="bt_navigator",
        name="bt_navigator",
        output="screen",
        parameters=[params_file],
        remappings=[odom_remap],
    )

    # Nav2 publishes Twist on /cmd_vel; the Jazzy diff_drive_controller needs TwistStamped
    stamper = Node(
        package="twist_stamper",
        executable="twist_stamper",
        name="cmd_vel_stamper",
        output="screen",
        parameters=[{"frame_id": "base_link"}],
        remappings=[
            ("cmd_vel_in", "/cmd_vel"),
            ("cmd_vel_out", "/diff_drive_controller/cmd_vel"),
        ],
    )

    lifecycle_manager = Node(
        package="nav2_lifecycle_manager",
        executable="lifecycle_manager",
        name="lifecycle_manager_navigation",
        output="screen",
        parameters=[{
            "autostart": True,
            "node_names": [
                "controller_server",
                "planner_server",
                "behavior_server",
                "bt_navigator",
            ],
        }],
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            "params_file",
            default_value=os.path.join(nav_share, "config", "nav2_params.yaml"),
        ),
        controller,
        planner,
        behaviors,
        bt_navigator,
        stamper,
        lifecycle_manager,
    ])