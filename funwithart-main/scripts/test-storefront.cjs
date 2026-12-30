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

history().then(() => {
  receipt();
  console.log('Order history retry, pagination and receipt totals passed');
}).catch(error => { console.error(error); process.exitCode = 1; });
