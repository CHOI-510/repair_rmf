import json, time, uvicorn
async def app(scope, receive, send):
    if scope['type'] != 'websocket': return
    await receive(); await send({'type': 'websocket.accept'})
    while True:
        e = await receive()
        if e['type'] == 'websocket.disconnect': return
        u = json.loads(e.get('text') or e.get('bytes'))
        if u.get('type') == 'fleet_state_update':
            for name, r in u['data'].get('robots', {}).items():
                l = r.get('location') or {}
                open('/out/fleet.jsonl', 'a').write(json.dumps({'wall': round(time.time(), 2), 'robot': name, 'status': r.get('status'), 'x': l.get('x'), 'y': l.get('y'), 'yaw': l.get('yaw'), 'map': l.get('map'), 't_ms': r.get('unix_millis_time'), 'commission': r.get('commission')}) + '\n')
uvicorn.run(app, host='127.0.0.1', port=7879, interface='asgi3', ws='wsproto', lifespan='off', log_level='warning')
