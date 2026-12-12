'use strict';

const $ = id => document.getElementById(id);
const svgNS = 'http://www.w3.org/2000/svg';
const unknown = 'UNKNOWN';
const queueStates = new Set(['queued', 'pending', 'dispatched']);
const colors = ['#66e3c5', '#9ac8ff'];
let config, graph, project, scale;

function element(parent, tag, value, css) {
  const child = document.createElement(tag);
  if (value != null) child.textContent = value;
  if (css) child.className = css;
  parent.append(child);
  return child;
}

function svg(parent, tag, attributes, text) {
  const node = document.createElementNS(svgNS, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (text != null) node.textContent = text;
  parent.append(node);
  return node;
}

function entry(parent, name, status, ...details) {
  const node = element(parent, 'div', null, 'entry');
  element(node, 'strong', name);
  element(node, 'b', ' · ' + (status ?? unknown));
  for (const detail of details.filter(value => value != null && value !== '')) {
    element(node, 'p', detail, 'meta');
  }
}

async function get(path) {
  const response = await fetch(path, {cache: 'no-store', signal: AbortSignal.timeout(2500)});
  if (!response.ok) throw Error(response.status);
  return response.json();
}

function setupMap() {
  graph = config.graph.levels[config.level];
  const image = config.map;
  if (image) {
    const [ox, oy, yaw] = image.origin;
    const c = Math.cos(yaw), s = Math.sin(yaw);
    project = (x, y) => [(c*(x-ox) + s*(y-oy))/image.resolution,
                           image.height - (-s*(x-ox) + c*(y-oy))/image.resolution];
    $('map').setAttribute('viewBox', `0 0 ${image.width} ${image.height}`);
    scale = Math.max(image.width, image.height) / 600;
  } else {
    project = (x, y) => [x, -y];
    const xs = graph.vertices.map(v => v.x), ys = graph.vertices.map(v => -v.y);
    const left = Math.min(...xs), top = Math.min(...ys);
    const width = Math.max(6, Math.max(...xs) - left);
    const height = Math.max(4, Math.max(...ys) - top);
    $('map').setAttribute('viewBox', `${left-1.5} ${top-1.5} ${width+3} ${height+3}`);
    scale = (width + 3) / 600;
  }
  $('map-meta').textContent = `${config.graph.name} / ${config.level} · ${config.graph_status} · ${image ? 'ROS occupancy map' : '배경 지도 없음'}`;
}

function line(parent, points, attrs = {}) {
  if (points.length < 2) return;
  svg(parent, 'polyline', {
    points: points.map(point => project(point[0], point[1]).join(',')).join(' '),
    fill: 'none', 'stroke-width': 3, 'vector-effect': 'non-scaling-stroke', ...attrs,
  });
}

function label(parent, x, y, text, dy = -8) {
  svg(parent, 'text', {x: x + 6*scale, y: y + dy*scale, fill: '#f7fcff',
    stroke: '#10222d', 'stroke-width': 3*scale, 'paint-order': 'stroke',
    'font-size': 12*scale, 'font-weight': 650}, text);
}

function renderMap(state) {
  const map = $('map');
  map.replaceChildren();
  if (config.map) svg(map, 'image', {href: '/map.png', width: config.map.width,
    height: config.map.height, opacity: 0.55});
  const snapshot = state.lanes.find(item => item.key === config.fleet);
  const closed = new Set(snapshot?.closed ?? []);
  for (const zone of config.locations?.zones ?? []) {
    if (!zone.polygon) continue;
    svg(map, 'polygon', {points: zone.polygon.map(p => project(...p).join(',')).join(' '),
      fill: '#a0b5c4', 'fill-opacity': .1, stroke: '#7f9ba9',
      'stroke-dasharray': '4 4', 'vector-effect': 'non-scaling-stroke'});
    label(map, ...project(...zone.polygon[0]), zone.name + ' · 후보');
  }
  for (const place of config.locations?.places ?? []) {
    const [cx,cy] = project(place.x, place.y);
    const dot = svg(map, 'circle', {cx, cy, r: 2*scale, fill: '#a0b5c4'});
    svg(dot, 'title', {}, place.name);
  }
  for (const zone of state.zone) {
    if (!['LOCKED', 'RESERVED'].includes(zone.status) || !zone.polygon || (zone.level && zone.level !== config.level)) continue;
    svg(map, 'polygon', {points: zone.polygon.map(p => project(...p).join(',')).join(' '),
      fill: zone.status === 'LOCKED' ? '#ff8488' : '#f9c46e', 'fill-opacity': .25});
  }
  const lanes = [...graph.lanes].sort((a, b) => Number(closed.has(a.id)) - Number(closed.has(b.id)));
  for (const lane of lanes) {
    const a = graph.vertices[lane.start], b = graph.vertices[lane.end];
    const isClosed = closed.has(lane.id);
    line(map, [[a.x,a.y],[b.x,b.y]], {
      stroke: isClosed ? '#ff8488' : '#547483', 'stroke-width': isClosed ? 6 : 3,
    });
    if (lane.label) label(map, ...project((a.x+b.x)/2,(a.y+b.y)/2), lane.label);
  }
  for (const [index, waypoint] of graph.vertices.entries()) {
    const [cx, cy] = project(waypoint.x, waypoint.y);
    svg(map, 'circle', {cx, cy, r: 3*scale, fill: '#a0b5c4'});
    const nearby = graph.vertices.slice(0, index).some(v => {
      const [x, y] = project(v.x, v.y);
      return Math.abs(cx-x) < 90*scale && Math.abs(cy-y) < 16*scale;
    });
    label(map, cx, cy, waypoint.name, nearby ? -23 : -8);
  }
  for (const [index, robot] of state.robots.entries()) {
    const group = svg(map, 'g', {opacity: robot.availability === 'FRESH' ? 1 : .55});
    const color = colors[index % colors.length];
    for (const route of robot.schedule?.segments ?? []) {
      line(group, route, {stroke: '#e9a3fc', 'stroke-dasharray': '2 6'});
    }
    let segment = [];
    for (const point of robot.plan?.points ?? []) {
      if (point[2] === config.level) segment.push(point);
      else {
        line(group, segment, {stroke: '#f9c46e', 'stroke-dasharray': '7 6'});
        segment = [];
      }
    }
    line(group, segment, {stroke: '#f9c46e', 'stroke-dasharray': '7 6'});
    for (const trail of robot.trail) {
      if (trail[0][2] === config.level) line(group, trail, {stroke: color});
    }
    const p = robot.pose;
    if (!p || p.level !== config.level) continue;
    const [cx, cy] = project(p.x, p.y);
    const [dx, dy] = project(p.x + Math.cos(p.yaw), p.y + Math.sin(p.yaw));
    const angle = Math.atan2(dy-cy, dx-cx) * 180/Math.PI;
    const marker = svg(group, 'g', {transform: `translate(${cx} ${cy}) rotate(${angle}) scale(${scale})`});
    svg(marker, 'path', {d: 'M 11 0 L -7 -7 L -4 0 L -7 7 Z', fill: color, stroke: '#081720'});
    const adjacent = state.robots.slice(0, index).some(other => {
      if (other.pose?.level !== config.level) return false;
      const [x, y] = project(other.pose.x, other.pose.y);
      return Math.abs(cx-x) < 54*scale && Math.abs(cy-y) < 18*scale;
    });
    label(group, cx, cy, robot.name, adjacent ? 33 : 17);
  }
}

function render(state) {
  renderMap(state);
  $('cursor').textContent = state.elapsed == null
    ? 'Live · ROS 155' : `${state.elapsed.toFixed(1)} s · ${state.replay_complete ? '재생 완료' : '재생 중'}`;
  const robots = $('robots'), tasks = $('tasks'), traffic = $('traffic'), timeline = $('timeline'), levels = $('levels');
  for (const panel of [robots,tasks,traffic,timeline,levels]) panel.replaceChildren();
  const sources = $('sources');
  sources.replaceChildren();
  const control = state.control;
  const controlFresh = control && state.cursor-control.at <= 3;
  for (const source of state.sources) {
    const age = source.age.toFixed(1) + ' s 전';
    const status = source.status !== 'RECEIVED' ? source.status :
      (source.key.includes('task') || source.key.includes('events')) ? '이벤트 수신 이력' :
        source.age > 3 ? 'STALE' : '수신 중';
    entry(sources, source.key, status, age);
  }
  if (controlFresh) {
    entry(sources, '관제 snapshot', control.estop ? 'ESTOP 보고' : '수신 중',
      `${(state.cursor-control.at).toFixed(1)} s 전`);
    for (const row of [...control.locations, ...control.equipment]) {
      entry(sources, row.key, row.status, row.holder, row.phase, row.position);
    }
  } else {
    entry(sources, '협동3 관제', control ? 'STALE' : unknown);
  }
  for (const r of state.robots) {
    entry(robots, r.name, r.availability, `이동 ${r.state} / 목표 ${r.plan?.goal ?? unknown}`,
      r.pose && `최근 pose ${r.pose.x.toFixed(2)}, ${r.pose.y.toFixed(2)} m · ${r.age.toFixed(1)} s 전 · ${r.pose.source ?? unknown}`,
      config.mode === 'live-fake' && r.pose?.source_stamp &&
        `원본 갱신 ${new Date(r.pose.source_stamp * 1000).toLocaleTimeString('ko-KR')}`,
      r.pose_health && `유효성 ${r.pose_health.status}`,
      r.participant && `Schedule ${r.participant.status} · ID ${r.participant.participant ?? unknown} · snapshot`,
      r.registration ? `Fleet ${r.registration.fleet} · Core 보고` : 'Fleet 등록 UNKNOWN',
      controlFresh && control.robots.find(row => row.name === r.name)?.status &&
        `관제 ${control.robots.find(row => row.name === r.name).status}`,
      r.plan && `예정 경로 출처 ${r.plan.source ?? unknown}`,
      r.schedule && `Itinerary ${r.schedule.segments.length}개 · ${r.schedule.source}`);
  }
  const queue = state.task.filter(t => queueStates.has(t.status));
  element(tasks, 'p', state.task.length ? `표시된 대기 작업 ${queue.length}건` : '작업 소스 UNKNOWN', 'meta');
  for (const task of [...queue, ...state.task.filter(t => !queueStates.has(t.status)).reverse()]) {
    entry(tasks, task.request_id ?? task.key, task.status,
      `RMF ID ${task.rmf_id ?? unknown} · 배정 ${task.robot ?? unknown}`,
      [task.category, task.phase, task.activity].filter(value => value != null).join(' / '),
      ...(task.details ?? []).map(d => typeof d === 'object' ? `${d.name ?? unknown} · ${d.status ?? unknown}` : d));
  }
  for (const row of controlFresh ? control.tasks : []) {
    entry(tasks, row.key + ' · 협동3 관제', row.status,
      row.robots.join(', '), row.workplace, row.step);
  }
  const groups = [['교통 협상', state.traffic], ['구역 잠금/예약', state.zone],
                  ['Lane Closure', state.lanes], ['장비', state.equipment]];
  for (const [name, data] of groups) {
    if (!data.length) entry(traffic, name, unknown);
    for (const item of data) entry(traffic, `${name} · ${item.key}`,
      item.closed ? `최근 보고 ${item.closed.join(', ') || '닫힌 lane 없음'}` : item.status,
      item.holder && `holder ${item.holder}`, item.detail,
      `출처 ${item.source ?? config.provenance} · ${Math.max(0,state.cursor-item.at).toFixed(1)} s 전`);
  }
  for (const e of state.events.slice(0, 30)) {
    if (!['robot','plan'].includes(e.type)) entry(timeline, `${e.type} / ${e.key}`, e.status,
      e.detail, `${Math.max(0,state.cursor-e.at).toFixed(1)} s 전`);
  }
  if (!timeline.children.length) entry(timeline, '이벤트', unknown);
  for (const level of ['L1','L2','L3']) {
    entry(levels, level, state.level.find(item => item.key === level)?.status ?? '미검증');
  }
}

function comparison(data) {
  const root = $('benchmark');
  root.replaceChildren();
  if (!data || (!data.runs?.length && !data.comparison?.length && !data.manifest?.length)) {
    element(root, 'p', '가져온 Benchmark 결과 없음', 'meta');
    return;
  }
  if (data.runs?.length) renderRunMetrics(root, data);
  for (const [title, rows, keys] of [
    ['공식 집계', data.comparison, ['scenario_id','environment','evidence_type','metric','fsm_mean','rmf_mean','verdict']],
    ['실행 이력', data.manifest, ['series','run_id','scenario','outcome','exit_code']],
  ]) {
    if (!rows?.length) continue;
    element(root, 'h3', title);
    const table = element(root, 'table');
    const header = element(element(table,'thead'),'tr');
    for (const key of keys) element(header,'th',key);
    const body = element(table, 'tbody');
    for (const row of rows) {
      const tr = element(body, 'tr');
      for (const key of keys) element(tr,'td',row[key] == null || row[key] === '' ? '미측정' : row[key]);
    }
  }
}

function renderRunMetrics(root, data) {
  element(root, 'p', `Benchmark 원본 분류 ${data.mode ?? unknown} · 제외 ${data.excluded ?? unknown}`, 'meta');
  const table = element(root,'table');
  const head = element(element(table,'thead'),'tr');
  for (const value of ['실행 / 시나리오','Backend','환경 / 근거','성공률','완료 평균 s',
    '작업/s','Queue 평균 s','로봇 배분 σ / 작업 수','교통 대기','복구 평균 s']) element(head,'th',value);
  const body = element(table,'tbody');
  for (const {metadata: m, metrics: v} of data.runs) {
    const row = element(body,'tr');
    for (const value of [`${m.run_id ?? unknown} / ${m.scenario_id ?? unknown}`,m.backend,
      `${m.environment ?? unknown} / ${m.evidence_type ?? unknown}`,v.success_rate,
      v.completion_s?.mean,v.throughput_tasks_s,v.queue_s?.mean,[v.distribution_stddev, ...Object.entries(v.robots ?? {})
        .map(([id, r]) => r.tasks == null ? null : id + ' ' + r.tasks)].filter(value => value != null).join(' / ') || null,
      Object.entries(v.robots ?? {}).map(([id, r]) => r.wait_duration == null ? null : id + ' ' + r.wait_duration + ' s').filter(Boolean).join(', ') || null,v.recovery_s?.mean]) {
      element(row,'td',typeof value === 'number' ? String(Number(value.toFixed(5))) : value ?? '미측정');
    }
  }
}

async function poll() {
  const connection = $('connection');
  try {
    if (!config) {
      config = await get('/api/config');
      setupMap();
      $('provenance').textContent = config.provenance === 'fixture' ? 'DEMO DATA · FIXTURE' : config.provenance.toUpperCase();
      $('backend').textContent = `Backend ${config.backend.toUpperCase()}`;
      get('/api/benchmark').then(comparison).catch(() => comparison(null));
    }
    render(await get('/api/state'));
    connection.textContent = 'Dashboard 연결됨';
    connection.dataset.health = 'up';
  } catch {
    config = null;
    connection.textContent = '연결 중단 · 화면 갱신 중지 · 재시도 중';
    connection.dataset.health = 'down';
  } finally {
    setTimeout(poll, 700);
  }
}

function clock() {
  $('clock').textContent = new Date().toLocaleTimeString('ko-KR');
}
if (new URLSearchParams(location.search).get('view') === 'benchmark') {
  document.body.classList.add('benchmark-view');
  $('comparison').open = true;
}
clock();
setInterval(clock, 1000);
poll();
