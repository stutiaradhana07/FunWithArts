// Offline checks for the legacy HTML scripts, with no live accounts or provider calls.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const vm = require('node:vm');
const read = file => readFileSync(join(__dirname, '..', file), 'utf8');

async function history() {
  const script = read('order-history.html').split('<script>').pop().split('</script>')[0];
  const root = { append(button) { this.more = button; } };
  const document = { getElementById: () => root, createElement: () => ({}) };
  let fail = true;
  const api = {
    getAuth: () => ({ token: 'synthetic' }), isLoggedIn: () => true,
    formatOrderStatus: () => 'Confirmed', formatMoney: String,
    buildProductMap: async () => new Map(),
    async fetchOrderPage(page) {
      if (page === 2 && fail) {
        fail = false;
        throw Error('offline');
      }
      return {
        next: page < 3,
        results: Array.from({ length: page === 3 ? 3 : 10 }, (_, i) => ({ id: (page - 1) * 10 + i + 1 })),
      };
    },
  };
  await vm.runInNewContext(script, { document, window: { UdaanAPI: api } });
  const ids = () => Array.from(root.innerHTML.matchAll(/Order #(\d+)/g), m => Number(m[1]));
  assert.equal(ids().length, 10);
  await root.more.onclick();
  assert.equal(ids().length, 10);
  assert.match(root.more.textContent, /Retry/);
  await root.more.onclick();
  assert.equal(ids().length, 20);
  await root.more.onclick();
  assert.deepEqual(ids(), Array.from({ length: 23 }, (_, i) => i + 1));
}

function receipt() {
  const source = read('checkout.html');
  const code = source.slice(source.indexOf('function buildOrderConfirmationPayload'), source.indexOf('var checkoutShippingFee'));
  const build = vm.runInNewContext(code + ';buildOrderConfirmationPayload', { getItemImage: () => '' });
  const result = build({ id: 1, subtotal: '300', shipping_fee: '45', total_amount: '345', items: [{ product_name: 'Bowl (Set)', quantity: 1, unit_price: 300 }] },
    { querySelector: () => null }, [{ qty: 1, basePrice: 100 }]);
  assert.equal(result.items[0].basePrice, 300);
  assert.equal(result.items[0].title, 'Bowl (Set)');
  assert.deepEqual([result.subtotal, result.shipping, result.total], [300, 45, 345]);
}

async function checkoutRetry() {
  const source = read('shared.js');
  const code = source.slice(source.indexOf('async function submitOrder'), source.indexOf('const cartNoticeKey'));
  const storage = new Map();
  const keys = [];
  const submit = vm.runInNewContext(code + ';submitOrder', {
    isLoggedIn: () => true, TextEncoder, crypto: require('node:crypto').webcrypto,
    sessionStorage: { getItem: k => storage.get(k), setItem: (k,v) => storage.set(k,v), removeItem: k => storage.delete(k) },
    request: async (_, options) => {
      keys.push(JSON.parse(options.body).checkout_key);
      if (keys.length === 1) throw Error('timeout');
      return { id: 12, status: 'pending' };
    },
  });
  await assert.rejects(submit({ quantity: 1 }), /timeout/);
  await submit({ quantity: 1 });
  await submit({ quantity: 2 });
  assert.ok(keys[0]);
  assert.equal(keys[0], keys[1]);
  assert.notEqual(keys[1], keys[2]);
}

async function sessionSafety() {
  const source = read('shared.js');
  let token = 'test-user';
  let respond;
  const request = vm.runInNewContext(source.slice(source.indexOf('async function request('),
    source.indexOf('async function healthCheck(')) + ';request', {
      apiBase: '/api', getAuth: () => ({ token }), isLoggedIn: () => true,
      setAuth: next => { token = next; }, getAuthHeaders: () => ({}),
      AbortController, setTimeout, clearTimeout,
      fetch: () => new Promise(resolve => { respond = resolve; }),
    });
  const pending = request('/auth/addresses/');
  token = 'other-user';
  respond({status:200, ok:true, json:async () => [{label:'Private'}]});
  await assert.rejects(pending, /Account changed/);
  const expired = request('/auth/addresses/');
  respond({status:401, ok:false, json:async () => ({})});
  await assert.rejects(expired, /session expired/);
  assert.equal(token, null);
}

history().then(sessionSafety).then(checkoutRetry).then(() => {
  receipt();
  console.log('Session expiry, account switching, checkout timeout retry, order history retry, pagination and receipt totals passed');
}).catch(error => { console.error(error); process.exitCode = 1; });
