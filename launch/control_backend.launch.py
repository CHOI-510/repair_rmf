# move_backend:=rmf 용: schedule + 상태 중계 + adapter (fake MoveTo 서버는 협동3 launch 가 띄운다)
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
        raise RuntimeError('Fake backend requires the dedicated ROS domain 141')
    if os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE') != 'LOCALHOST':
        raise RuntimeError('Fake backend requires LOCALHOST discovery')
    share = Path(get_package_share_directory('repair_rmf'))
    return LaunchDescription([
        DeclareLaunchArgument('server_uri', default_value='ws://127.0.0.1:7878/_internal'),
        DeclareLaunchArgument('goal_timeout_sec', default_value='12.0'),
        DeclareLaunchArgument('ownership_db', default_value=''),
        DeclareLaunchArgument('require_move_permit', default_value='false'),
        DeclareLaunchArgument('zone_lanes_file', default_value=''),
        Node(package='rmf_traffic_ros2', executable='rmf_traffic_schedule', output='screen'),
        Node(package='repair_rmf', executable='task_state_relay', output='screen'),
        Node(
            package='repair_rmf', executable='adapter', output='screen',
            parameters=[{
                'graph_file': str(share / 'config/fake.graph.yaml'),
                'fleet_file': str(share / 'config/fake.fleet.yaml'),
                'server_uri': ParameterValue(LaunchConfiguration('server_uri'), value_type=str),
                'ownership_db': ParameterValue(LaunchConfiguration('ownership_db'), value_type=str),
                'require_move_permit': ParameterValue(
                    LaunchConfiguration('require_move_permit'), value_type=bool),
                'zone_lanes_file': ParameterValue(LaunchConfiguration('zone_lanes_file'), value_type=str),
                'goal_timeout_sec': ParameterValue(
                    LaunchConfiguration('goal_timeout_sec'), value_type=float),
            }],
        ),
    ])
