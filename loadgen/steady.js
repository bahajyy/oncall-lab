// Steady background load for the shop: checkouts and product browsing at a fixed rate.
// Usage: DURATION=60s BASE_URL=http://localhost:8080 k6 run loadgen/steady.js
import http from 'k6/http';
import { check } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8080';
const DURATION = __ENV.DURATION || '60s';
const JSON_HEADERS = { headers: { 'Content-Type': 'application/json' } };

export const options = {
  scenarios: {
    checkout: {
      executor: 'constant-arrival-rate',
      exec: 'checkout',
      rate: 5,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: 10,
      maxVUs: 50,
    },
    browse: {
      executor: 'constant-arrival-rate',
      exec: 'browse',
      rate: 10,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: 10,
      maxVUs: 50,
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    'http_req_duration{scenario:checkout}': ['p(95)<500'],
  },
};

function randInt(min, max) {
  return min + Math.floor(Math.random() * (max - min + 1));
}

export function checkout() {
  const count = randInt(1, 3);
  const items = [];
  for (let i = 0; i < count; i++) {
    items.push({ product_id: randInt(1, 200), quantity: randInt(1, 3) });
  }
  const res = http.post(`${BASE_URL}/checkout`, JSON.stringify({ customer_id: `load-${__VU}`, items }), JSON_HEADERS);
  check(res, { 'checkout 201': (r) => r.status === 201 });
}

export function browse() {
  const res = http.get(`${BASE_URL}/products`);
  check(res, { 'products 200': (r) => r.status === 200 });
}
