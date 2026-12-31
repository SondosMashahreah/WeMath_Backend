// Optional additional test. Deliberately no configurable target or redirects.
import http from 'k6/http';
import {check, sleep} from 'k6';

const base = 'http://127.0.0.1:8118';
const paths = ['/api/health', '/api/db-health', '/api/curriculum/catalog'];
const params = {redirects: 0, timeout: '10s'};
export const options = {
  stages: (__ENV.MODE === 'stress' ? [15, 30, 45, 0] : [5, 10, 0])
    .map(target => ({target, duration: '10s'})),
  thresholds: {
    http_req_failed: [{threshold: 'rate<0.05', abortOnFail: true}],
    http_req_duration: ['p(95)<2000'],
    checks: ['rate==1'],
  },
};

export function setup() {
  const ready = http.get(base + '/qa-ready', params);
  if (ready.status !== 200 || ready.json('isolated') !== true) {
    throw new Error('Start the disposable QA server first');
  }
}

export default function () {
  const path = paths[(__VU + __ITER) % paths.length];
  const response = http.get(base + path, params);
  check(response, {
    'expected status and payload': r => r.status === 200 &&
      (path === paths[2] ? Array.isArray(r.json('books')) && r.json('books').length > 0
        : r.json('success') === true),
  });
  sleep(0.5);
}

export function teardown() {
  check(http.get(base + paths[1], params), {
    'database recovered': r => r.status === 200 && r.json('success') === true,
  });
}
