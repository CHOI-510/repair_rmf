"""RMF fleet adapter 의 websocket 상태(task_state_update)를 ROS 토픽 /repair_rmf/task_states 로 중계.

Jazzy RMF 는 작업 완료를 ROS 토픽으로 내지 않으므로, 관제(move_backend:=rmf)가 볼 수 있게 옮겨 싣는다.
127.0.0.1 에서만 받는다.
"""
import json
import threading

import rclpy
import uvicorn
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import String


def main():
    rclpy.init()
    node = rclpy.create_node('repair_rmf_task_state_relay')
    port = node.declare_parameter('port', 7878).value
    pub = node.create_publisher(
        String, '/repair_rmf/task_states',
        QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL))

    async def app(scope, receive, send):
        if scope['type'] != 'websocket':
            return
        await receive()
        await send({'type': 'websocket.accept'})
        while True:
            event = await receive()
            if event['type'] == 'websocket.disconnect':
                return
            update = json.loads(event.get('text') or event.get('bytes'))
            if update.get('type') == 'task_state_update':
                pub.publish(String(data=json.dumps(update['data'])))

    server = uvicorn.Server(uvicorn.Config(
        app, host='127.0.0.1', port=port, interface='asgi3', ws='wsproto',
        lifespan='off', log_level='warning'))
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        server.should_exit = True
        thread.join(5)
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
