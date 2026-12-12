import os
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    if os.environ.get('ROS_DOMAIN_ID') != '141':
        raise RuntimeError('PoC 1 requires the dedicated ROS domain 141')
    if os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE') != 'LOCALHOST':
        raise RuntimeError('PoC 1 requires LOCALHOST discovery')
    share = Path(get_package_share_directory('repair_rmf'))
    return LaunchDescription([
        DeclareLaunchArgument('server_uri', default_value=''),
        DeclareLaunchArgument('goal_timeout_sec', default_value='12.0'),
        Node(package='rmf_traffic_ros2', executable='rmf_traffic_schedule', output='screen'),
        Node(package='repair_navigation', executable='fake_move_to_server',
             namespace='robot1', output='screen'),
        Node(
            package='repair_rmf', executable='adapter', output='screen',
            parameters=[{
                'graph_file': str(share / 'config/fake.graph.yaml'),
                'fleet_file': str(share / 'config/fake.fleet.yaml'),
                'server_uri': ParameterValue(LaunchConfiguration('server_uri'), value_type=str),
                'goal_timeout_sec': ParameterValue(
                    LaunchConfiguration('goal_timeout_sec'), value_type=float),
            }],
        ),
    ])
