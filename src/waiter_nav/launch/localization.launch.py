import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    nav_share = get_package_share_directory("waiter_nav")

    map_yaml = LaunchConfiguration("map")
    params_file = LaunchConfiguration("params_file")

    # Humble and older use "differential"; Jazzy and newer use the plugin name.
    distro = os.environ.get("ROS_DISTRO", "jazzy")
    if distro in ("foxy", "galactic", "humble"):
        motion_model = "differential"
    else:
        motion_model = "nav2_amcl::DifferentialMotionModel"

    map_server = Node(
        package="nav2_map_server",
        executable="map_server",
        name="map_server",
        output="screen",
        parameters=[params_file, {"yaml_filename": map_yaml}],
    )

    amcl = Node(
        package="nav2_amcl",
        executable="amcl",
        name="amcl",
        output="screen",
        parameters=[params_file, {"robot_model_type": motion_model}],
    )

    lifecycle_manager = Node(
        package="nav2_lifecycle_manager",
        executable="lifecycle_manager",
        name="lifecycle_manager_localization",
        output="screen",
        parameters=[{
            "autostart": True,
            "node_names": ["map_server", "amcl"],
        }],
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            "map",
            default_value=os.path.join(nav_share, "maps", "restaurant_map.yaml"),
        ),
        DeclareLaunchArgument(
            "params_file",
            default_value=os.path.join(nav_share, "config", "amcl_params.yaml"),
        ),
        map_server,
        amcl,
        lifecycle_manager,
    ])
