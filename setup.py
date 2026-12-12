from glob import glob
from setuptools import setup

setup(
    name='repair_rmf',
    version='0.1.0',
    packages=['repair_rmf'],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/repair_rmf']),
        ('share/repair_rmf', ['package.xml']),
        ('share/repair_rmf/config', glob('config/*.yaml')),
        ('share/repair_rmf/launch', glob('launch/*.launch.py')),
    ],
    entry_points={'console_scripts': [
        'adapter = repair_rmf.adapter:main',
        'l1_observer = repair_rmf.l1_observer:main',
        'task_state_relay = repair_rmf.task_state_relay:main',
    ]},
)
