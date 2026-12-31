// ── GOOGLE ANALYTICS INTEGRATION ──────────────────────────────────────────
(function() {
    if (window.gtag || !['www.funwithartstudio.com', 'funwithartstudio.com'].includes(location.hostname)) return;
    if (/^\/(reset-password|forgot-password|orders)(?:\.html|\/|$)/.test(location.pathname)) return;
    var MEASUREMENT_ID = 'G-VTEFQG4PX3';

    // 1. Dynamically load the Google Analytics script
    var gaScript = document.createElement('script');
    gaScript.async = true;
    gaScript.src = 'https://www.googletagmanager.com/gtag/js?id=' + MEASUREMENT_ID;
    document.head.appendChild(gaScript);

    // 2. Initialize the global dataLayer and gtag function
    window.dataLayer = window.dataLayer || [];
    window.gtag = function() {
        window.dataLayer.push(arguments);
    };

    // 3. Configure Google Analytics
    window.gtag('js', new Date());
    window.gtag('config', MEASUREMENT_ID, {
        page_location: location.origin + location.pathname,
        page_referrer: document.referrer ? new URL(document.referrer).origin : ''
    });
})();
// ─────────────────────────────────────────────────────────────────────────

(function () {
  const apiBase = window.__UDAAN_API_BASE__ || 'http://127.0.0.1:8000/api';

  const STORAGE_KEYS = {
    cart: 'udaan_cart_v2',
    wishlist: 'udaan_wishlist_v2',
    activeProduct: 'udaan_active_product',
    auth: 'udaan_auth_v1',
  };

  const normalize = (value) =>
    String(value || '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, ' ')
      .trim();

  function getAuth() {
    try {
      const raw = localStorage.getItem(STORAGE_KEYS.auth);
      return raw ? JSON.parse(raw) : null;
    } catch (error) {
      return null;
    }
  }

  function setAuth(auth) {
    if (getAuth()?.token !== auth?.token) {
      localStorage.removeItem('udaan_last_order_confirmation');
      localStorage.removeItem('unselectedCartItemIds');
      sessionStorage.removeItem('studio_booking_contact');
    }
    if (auth) {
      localStorage.setItem(STORAGE_KEYS.auth, JSON.stringify(auth));
    } else {
      localStorage.removeItem(STORAGE_KEYS.auth);
    }
    document.dispatchEvent(new CustomEvent('udaan:auth-change', { detail: { auth: getAuth() } }));
  }

  function isLoggedIn() {
    return Boolean(getAuth()?.token);
  }

  function getAuthHeaders() {
    const auth = getAuth();
    if (!auth?.token) return {};
    return { Authorization: `Token ${auth.token}` };
  }

  function formatApiError(payload, status) {
    if (status === 429) return 'Too many requests. Please wait before trying again.';
    if (status >= 500) return 'The studio service is temporarily unavailable. Please try again shortly.';
    if (!payload) return 'We could not complete your request. Please try again.';
    if (typeof payload === 'string') return payload;
    if (payload.error) return payload.error;
    if (payload.detail) return payload.detail;
    const firstKey = Object.keys(payload)[0];
    if (firstKey) {
      const value = payload[firstKey];
      if (Array.isArray(value)) return String(value[0]);
      if (typeof value === 'string') return value;
    }
    return JSON.stringify(payload);
  }

  function getOrCreateGuestSessionId() {
    let sessionId = localStorage.getItem('udaan_guest_session_id');
    if (!sessionId) {
      sessionId = 'guest_' + Math.random().toString(36).substring(2, 15) + Math.random().toString(36).substring(2, 15);
      localStorage.setItem('udaan_guest_session_id', sessionId);
    }
    return sessionId;
  }

  async function request(path, options = {}) {
    let finalPath = path;
    const finalOptions = { ...options };

    if (!isLoggedIn() && !finalPath.includes('/auth/')) {
      const sessionId = getOrCreateGuestSessionId();
      const method = (options.method || 'GET').toUpperCase();

      // 1. Inject into Query Params for GET, DELETE, or requests without body
      if (method === 'GET' || method === 'DELETE' || !options.body) {
        const urlSeparator = finalPath.includes('?') ? '&' : '?';
        if (!finalPath.includes('session_id=')) {
          finalPath = `${finalPath}${urlSeparator}session_id=${encodeURIComponent(sessionId)}`;
        }
      } 
      // 2. Inject into request body for POST, PATCH, PUT requests with JSON body
      else if (options.body && typeof options.body === 'string') {
        try {
          const parsedBody = JSON.parse(options.body);
          if (parsedBody && typeof parsedBody === 'object' && !parsedBody.session_id) {
            parsedBody.session_id = sessionId;
            finalOptions.body = JSON.stringify(parsedBody);
          }
        } catch (e) {
          // If body is not JSON or fails to parse, leave as is
        }
      }
    }

    const owner = getAuth()?.token;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 30000);
    let response;
    try {
      response = await fetch(`${apiBase}${finalPath}`, {
      ...finalOptions,
      signal: finalOptions.signal || controller.signal,
      headers: {
        'Content-Type': 'application/json',
        ...getAuthHeaders(),
        ...(finalOptions.headers || {}),
      },
      });
    } catch (error) {
      if (error.name === 'AbortError') throw new Error('Request timed out. Check your order history before retrying a purchase.');
      throw new Error('Connection lost. Check your internet connection and try again.');
    } finally {
      clearTimeout(timeout);
    }

    let payload = null;
    try {
      payload = await response.json();
    } catch (error) {
      payload = null;
    }

    if (owner !== getAuth()?.token) throw new Error('Account changed. Reload this page.');
    if (response.status === 401 && owner && !path.startsWith('/auth/login')) {
      setAuth(null);
      throw new Error('Your session expired. Sign in to continue.');
    }
    if (!response.ok) {
      throw new Error(formatApiError(payload, response.status));
    }

    if (response.status === 204) return null;
    return payload;
  }

  async function healthCheck() {
    return request('/health/');
  }

  async function fetchProducts() {
    return request('/products/');
  }

  async function searchProducts(query, options = {}) {
    const params = new URLSearchParams();
    params.set('q', String(query || '').trim());
    if (options.category) params.set('category', options.category);
    if (options.is_new) params.set('is_new', 'true');
    if (options.limit) params.set('limit', String(options.limit));
    return request(`/search/?${params.toString()}`);
  }

  async function checkDelivery(pincode) {
    return request(`/delivery-check/?pincode=${encodeURIComponent(pincode)}`);
  }

  async function subscribeNewsletter(email) {
    return request('/blogs/subscribe/', {
      method: 'POST',
      body: JSON.stringify({ email }),
    });
  }

  function showAuthModal(message = "An account is required to perform this action.") {
    if (document.getElementById('udaan-auth-modal')) return;

    const overlay = document.createElement('div');
    overlay.id = 'udaan-auth-modal';
    overlay.style.cssText = `
      position: fixed;
      top: 0;
      left: 0;
      width: 100vw;
      height: 100vh;
      background: rgba(42, 31, 26, 0.4);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      z-index: 999999;
      display: flex;
      align-items: center;
      justify-content: center;
      opacity: 0;
      transition: opacity 0.4s cubic-bezier(0.165, 0.84, 0.44, 1);
      padding: 20px;
    `;

    const card = document.createElement('div');
    card.style.cssText = `
      background: #FAF6F0;
      border: 1px solid rgba(215, 168, 141, 0.35);
      border-radius: 28px;
      padding: 3rem 2.5rem;
      max-width: 480px;
      width: 100%;
      text-align: center;
      box-shadow: 0 24px 64px rgba(42, 31, 26, 0.15);
      transform: scale(0.9) translateY(20px);
      opacity: 0;
      transition: all 0.4s cubic-bezier(0.165, 0.84, 0.44, 1);
      position: relative;
    `;

    const closeBtn = document.createElement('button');
    closeBtn.innerHTML = '✕';
    closeBtn.style.cssText = `
      position: absolute;
      top: 20px;
      right: 24px;
      background: none;
      border: none;
      font-size: 1.1rem;
      color: #8a776c;
      cursor: pointer;
      transition: color 0.3s;
      outline: none;
    `;
    closeBtn.addEventListener('mouseenter', () => closeBtn.style.color = '#c47a5a');
    closeBtn.addEventListener('mouseleave', () => closeBtn.style.color = '#8a776c');
    closeBtn.onclick = closeModal;

    const iconContainer = document.createElement('div');
    iconContainer.innerHTML = `
      <svg width="60" height="60" viewBox="0 0 80 100" fill="none" stroke="#c47a5a" stroke-width="2" style="margin-bottom: 1.5rem; display: inline-block;">
        <path d="M25 35 Q40 20 55 35 L58 70 Q40 88 22 70 Z" stroke-linecap="round" stroke-linejoin="round" />
        <ellipse cx="40" cy="32" rx="18" ry="6" />
        <path d="M32 50 Q40 58 48 50" stroke-width="1.5" stroke-linecap="round" />
      </svg>
    `;

    const title = document.createElement('h2');
    title.innerText = 'Join the Studio';
    title.style.cssText = `
      font-family: 'Playfair Display', serif;
      font-style: italic;
      font-size: 2.2rem;
      color: #1f1410;
      margin-bottom: 0.85rem;
      font-weight: 700;
    `;

    const desc = document.createElement('p');
    desc.innerText = message;
    desc.style.cssText = `
      font-family: 'Lato', sans-serif;
      font-size: 0.95rem;
      color: #6b5e56;
      line-height: 1.6;
      margin-bottom: 2.25rem;
      letter-spacing: 0.2px;
    `;

    const btnContainer = document.createElement('div');
    btnContainer.style.cssText = `
      display: flex;
      flex-direction: column;
      gap: 0.75rem;
      width: 100%;
    `;

    const registerBtn = document.createElement('button');
    registerBtn.innerText = 'Create an Account';
    registerBtn.style.cssText = `
      background: #c47a5a;
      color: #fff;
      border: none;
      padding: 1rem 2rem;
      border-radius: 50px;
      font-family: 'Syne', sans-serif;
      font-size: 0.78rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 1.5px;
      cursor: pointer;
      box-shadow: 0 4px 15px rgba(196, 122, 90, 0.25);
      transition: all 0.3s cubic-bezier(0.165, 0.84, 0.44, 1);
    `;
    registerBtn.addEventListener('mouseenter', () => {
      registerBtn.style.background = '#6b3f30';
      registerBtn.style.transform = 'translateY(-2px)';
      registerBtn.style.boxShadow = '0 8px 24px rgba(107, 63, 48, 0.25)';
    });
    registerBtn.addEventListener('mouseleave', () => {
      registerBtn.style.background = '#c47a5a';
      registerBtn.style.transform = 'translateY(0)';
      registerBtn.style.boxShadow = '0 4px 15px rgba(196, 122, 90, 0.25)';
    });
    registerBtn.onclick = () => navigateTo('/login?tab=register');

    const loginBtn = document.createElement('button');
    loginBtn.innerText = 'Sign In';
    loginBtn.style.cssText = `
      background: transparent;
      color: #c47a5a;
      border: 1px solid rgba(196, 122, 90, 0.4);
      padding: 0.9rem 2rem;
      border-radius: 50px;
      font-family: 'Syne', sans-serif;
      font-size: 0.78rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 1.5px;
      cursor: pointer;
      transition: all 0.3s cubic-bezier(0.165, 0.84, 0.44, 1);
    `;
    loginBtn.addEventListener('mouseenter', () => {
      loginBtn.style.background = 'rgba(196, 122, 90, 0.05)';
      loginBtn.style.borderColor = '#c47a5a';
      loginBtn.style.transform = 'translateY(-1px)';
    });
    loginBtn.addEventListener('mouseleave', () => {
      loginBtn.style.background = 'transparent';
      loginBtn.style.borderColor = 'rgba(196, 122, 90, 0.4)';
      loginBtn.style.transform = 'translateY(0)';
    });
    loginBtn.onclick = () => navigateTo('/login');

    btnContainer.appendChild(registerBtn);
    btnContainer.appendChild(loginBtn);
    card.appendChild(closeBtn);
    card.appendChild(iconContainer);
    card.appendChild(title);
    card.appendChild(desc);
    card.appendChild(btnContainer);
    overlay.appendChild(card);
    document.documentElement.appendChild(overlay);

    // Force a synchronous layout reflow to guarantee the transition starts
    overlay.offsetHeight;

    overlay.style.opacity = '1';
    card.style.opacity = '1';
    card.style.transform = 'scale(1) translateY(0)';

    function closeModal() {
      overlay.style.opacity = '0';
      card.style.opacity = '0';
      card.style.transform = 'scale(0.9) translateY(20px)';
      setTimeout(() => overlay.remove(), 400);
    }

    function navigateTo(path) {
      closeModal();
      setTimeout(() => {
        window.location.href = path;
      }, 300);
    }

    overlay.addEventListener('click', (e) => {
      if (e.target === overlay) closeModal();
    });
  }

  async function submitOrder(payload) {
    if (!isLoggedIn()) {
      showAuthModal("To place your order and secure these handcrafted ceramics, please sign in or create an artisan account.");
      throw new Error("Authentication required");
    }
    // Retain the same key after a timeout or a dismissed payment dialog.
    const bytes = new TextEncoder().encode(JSON.stringify(payload));
    const digest = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))).join('.');
    const slot = 'fwa_checkout_' + digest;
    const key = sessionStorage.getItem(slot) || crypto.randomUUID();
    sessionStorage.setItem(slot, key);
    const order = await request('/orders/', {
      method: 'POST',
      body: JSON.stringify({ ...payload, checkout_key: key }),
    });
    if (order.status === 'cancelled') {
      sessionStorage.removeItem(slot);
      throw new Error('This reservation expired. Please check stock and try again.');
    }
    sessionStorage.setItem('fwa_order_' + order.id, slot);
    return order;
  }

  const cartNoticeKey = 'fwa_cart_adjustments';

  function showCartNotice(rows) {
    if (document.getElementById('fwa-cart-update')) return;
    const card = document.createElement('aside');
    card.id = 'fwa-cart-update';
    card.setAttribute('aria-label', 'Cart update');
    card.innerHTML = `
      <style>
        #fwa-cart-update {
          position:fixed; z-index:100000; right:clamp(12px,3vw,36px);
          bottom:calc(16px + env(safe-area-inset-bottom)); width:min(398px,calc(100vw - 24px));
          max-height:60dvh; overflow:auto; box-sizing:border-box; padding:22px;
          background:#fffaf4; color:#31241f; border:1px solid #e6d5c6; border-radius:20px;
          box-shadow:0 12px 40px #40221726; font:15px/1.5 Lato,Arial,sans-serif; text-align:left;
        }
        #fwa-cart-update .studio {color:#924627;font:700 11px/1.4 Syne,Arial,sans-serif;letter-spacing:2px}
        #fwa-cart-update strong {display:block;font:italic 700 24px/1.22 "Playfair Display",Georgia,serif;margin:10px 0}
        #fwa-cart-update button {position:absolute;right:6px;top:6px;width:44px;height:44px;
          border:0;background:transparent;color:#583e31;cursor:pointer;font:24px Arial}
        #fwa-cart-update ul {list-style:none;margin:6px 0 0;padding:0;overflow-wrap:anywhere}
        #fwa-cart-update li {margin:4px 0;font-weight:700}
        #fwa-cart-update .actions {display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:16px}
        #fwa-cart-update a {flex:auto;text-align:center;font:700 14px/1.25 Lato,Arial,sans-serif;
          padding:14px 8px;border-radius:28px;color:#783719;text-decoration:underline;text-underline-offset:3px}
        #fwa-cart-update a:first-child {background:#934927;color:white;text-decoration:none}
        #fwa-cart-update :focus-visible {outline:2px solid #36251d;outline-offset:2px}
      </style>
      <div class="studio">FUN WITH ART</div>
      <button type="button" aria-label="Dismiss cart update">×</button>
      <div role="status" aria-atomic="true"></div>
      <div class="actions"><a href="/cart">Review Cart</a><a href="/collection">Continue Shopping</a></div>`;
    const dismiss = () => card.remove();
    card.querySelector('button').onclick = dismiss;
    card.addEventListener('keydown', e => { if (e.key === 'Escape') dismiss(); });
    document.body.appendChild(card);
    const message = card.querySelector('[role="status"]');
    message.innerHTML = '<strong>Your cart has been updated</strong>We removed these items because of limited availability:<ul></ul>';
    const list = message.querySelector('ul');
    for (const row of rows) {
      const item = document.createElement('li');
      item.textContent = row.removed + ' × ' + row.product + (row.option === 'set' ? ' (set)' : ' (individual)');
      list.appendChild(item);
    }
    document.addEventListener('udaan:auth-change', dismiss, { once:true });
    window.addEventListener('storage', e => { if (!e.key || e.key === STORAGE_KEYS.auth) dismiss(); });
    window.addEventListener('pagehide', dismiss, { once:true });
  }

  function restoreCartNotice() {
    try {
      const raw = sessionStorage.getItem(cartNoticeKey);
      if (!raw) return false;
      sessionStorage.removeItem(cartNoticeKey);
      const notice = JSON.parse(raw);
      if (!isLoggedIn() || notice.owner !== getAuth()?.user?.id || recoveringPassword() ||
          Date.now() - notice.time > 120000 || !Array.isArray(notice.rows) || !notice.rows.length) return false;
      showCartNotice(notice.rows);
      return true;
    } catch { return false; }
  }

  async function syncGuestCartAndWishlist() {
    try {
      await syncGuestWishlistToServer();
    } catch (err) {
      console.warn('Could not sync guest wishlist:', err);
    }
    const sessionId = localStorage.getItem('udaan_guest_session_id');
    if (sessionId) {
      try {
        const merged = await mergeGuestCart(sessionId);
        if (merged.adjustments?.length) {
          document.getElementById('fwa-welcome-gift-close')?.click();
          try {
            sessionStorage.setItem(cartNoticeKey, JSON.stringify({
              owner: getAuth()?.user?.id, time: Date.now(), rows: merged.adjustments,
            }));
          } catch {
            // Storage restrictions must not interrupt a completed merge.
            showCartNotice(merged.adjustments);
          }
        }
        localStorage.removeItem('udaan_guest_session_id');
      } catch (err) {
        console.warn('Could not merge guest cart:', err);
      }
    }
  }

  async function registerUser({ username, email, password }) {
    const payload = await request('/auth/register/', {
      method: 'POST',
      body: JSON.stringify({ username, email, password }),
    });
    setAuth({ token: payload.token, user: payload.user });
    await syncGuestCartAndWishlist();
    return payload;
  }

  async function loginUser({ username, password }) {
   const payload = await request('/auth/login/', {
     method: 'POST',
     body: JSON.stringify({ username, password }),
   });
   setAuth({ token: payload.token, user: payload.user });
   await syncGuestCartAndWishlist();
   return payload;
 }

 async function googleLogin(idToken) {
   const payload = await request('/auth/google/', {
     method: 'POST',
     body: JSON.stringify({ id_token: idToken }),
   });
   setAuth({ token: payload.token, user: payload.user });
   await syncGuestCartAndWishlist();
   return payload;
 }

  async function logoutUser() {
    try {
      if (isLoggedIn()) {
        await request('/auth/logout/', { method: 'POST' });
      }
    } catch (error) {
      // Token may already be invalid — still clear local session.
    } finally {
      if (window.google?.accounts?.id) {
        try {
          google.accounts.id.disableAutoSelect();
        } catch (e) {
          console.warn('Failed to call disableAutoSelect:', e);
        }
      }
      setAuth(null);
    }
  }

  async function requestPasswordReset(email) {
    return request('/auth/password_reset/', {
      method: 'POST',
      body: JSON.stringify({ email }),
    });
  }

  async function confirmPasswordReset(uidb64, token, newPassword) {
    return request('/auth/password_reset_confirm/', {
      method: 'POST',
      body: JSON.stringify({ uidb64, token, new_password: newPassword }),
    });
  }

  async function fetchBlogPosts() {
    return request('/blogs/');
  }

  async function fetchBlogPost(slug) {
    return request(`/blogs/${slug}/`);
  }

  async function fetchCurrentUser() {
    const payload = await request('/auth/me/');
    const auth = getAuth();
    if (auth) {
      setAuth({ ...auth, user: payload });
    }
    return payload;
  }

  async function fetchCurrentProfile() {
    return request('/users/profile/');
  }

  async function updateCurrentUser(payload = {}) {
    const nextUser = {};
    const nextProfile = {};

    if (payload.username != null) {
      nextUser.username = String(payload.username).trim();
    }

    if (payload.phone != null) {
      nextProfile.phone = String(payload.phone).trim();
    }

    let user = getAuth()?.user || null;
    let profile = null;

    if (Object.keys(nextUser).length > 0) {
      user = await request('/auth/me/', {
        method: 'PATCH',
        body: JSON.stringify(nextUser),
      });

      const auth = getAuth();
      if (auth) {
        setAuth({ ...auth, user });
      }
    }

    if (Object.keys(nextProfile).length > 0) {
      profile = await request('/users/profile/', {
        method: 'PATCH',
        body: JSON.stringify(nextProfile),
      });
    }

    return { ...(user || {}), ...(profile || {}) };
  }

  async function fetchOrderPage(page = 1) {
    const data = await request('/orders/?page=' + page);
    if (Array.isArray(data)) return { results: data, next: null };
    if (!Array.isArray(data?.results)) throw new Error('Unable to load orders. Please retry.');
    return data;
  }

  async function fetchOrders() {
    const orders = new Map();
    const owner = getAuth()?.token;
    for (let page = 1; ; page++) {
      const data = await fetchOrderPage(page);
      if (owner !== getAuth()?.token) throw new Error('Account changed. Reload this page.');
      const before = orders.size;
      data.results.forEach(order => orders.set(order.id, order));
      if (!data.next) return Array.from(orders.values());
      if (orders.size === before) throw new Error('Could not load more orders. Please retry.');
    }
  }

  function fetchAddresses() {
    return request('/auth/addresses/');
  }

  function saveAddress(data, id) {
    return request('/auth/addresses/' + (id ? id + '/' : ''), {
      method: id ? 'PATCH' : 'POST', body: JSON.stringify(data),
    });
  }

  function deleteAddress(id) {
    return request('/auth/addresses/' + id + '/', { method: 'DELETE' });
  }

  async function fetchOrder(orderId) {
    return request(`/orders/${orderId}/`);
  }

  async function guestOrderLookup(orderId, contactEmail, code) {
    return request('/orders/lookup/', {
      method: 'POST',
      body: JSON.stringify({ order_id: orderId, contact_email: contactEmail, code }),
    });
  }

  async function fetchWorkshops() {
    return request('/workshops/');
  }

  async function fetchWorkshop(workshopId) {
    return request(`/workshops/${workshopId}/`);
  }

  async function initiateWorkshopPayment(workshopId, seats = 1, bookingDetails = {}) {
    if (!isLoggedIn()) {
      showAuthModal("To reserve a seat in our pottery workshops and experience the wheel, please sign in or create an artisan account.");
      throw new Error("Authentication required");
    }
    return request('/workshops/initiate-payment/', {
      method: 'POST',
      body: JSON.stringify(bookingDetails.booking_type === 'home_tuition'
        ? bookingDetails
        : { workshop_id: workshopId, seats, ...bookingDetails }),
    });
  }

  async function verifyWorkshopPayment(razorpay_order_id, razorpay_payment_id, razorpay_signature) {
    return request('/workshops/payment/verify/', {
      method: 'POST',
      body: JSON.stringify({ razorpay_order_id, razorpay_payment_id, razorpay_signature }),
    });
  }

  async function initiateOrderPayment(orderId) {
    return request('/payments/create-order/', {
      method: 'POST',
      body: JSON.stringify({ order_id: orderId }),
    });
  }

  async function verifyOrderPayment(razorpay_order_id, razorpay_payment_id, razorpay_signature) {
    return request('/payments/verify/', {
      method: 'POST',
      body: JSON.stringify({ razorpay_order_id, razorpay_payment_id, razorpay_signature }),
    });
  }

  async function fetchExchange(exchangeId) {
    return request(`/exchanges/${exchangeId}/`);
  }

  async function initiateExchangePayment(exchangeId) {
    return request(`/exchanges/${exchangeId}/create-payment-order/`, {
      method: 'POST',
    });
  }

  async function verifyExchangePayment(exchangeId, razorpay_order_id, razorpay_payment_id, razorpay_signature) {
    return request(`/exchanges/${exchangeId}/verify-payment/`, {
      method: 'POST',
      body: JSON.stringify({ razorpay_order_id, razorpay_payment_id, razorpay_signature }),
    });
  }

  async function fetchMyBookings() {
    return request('/workshops/bookings/');
  }

  async function fetchWishlist() {
    return request('/users/wishlist/');
  }

  async function addToWishlist(productId) {
    if (!isLoggedIn()) {
      showAuthModal("To save these curated clay pieces to your wishlist, please sign in or create an artisan account.");
      throw new Error("Authentication required");
    }
    return request('/users/wishlist/', {
      method: 'POST',
      body: JSON.stringify({ product_id: productId }),
    });
  }

  async function removeFromWishlist(productId) {
    if (!isLoggedIn()) {
      showAuthModal("To manage your saved wishlist, please sign in or register.");
      throw new Error("Authentication required");
    }
    return request(`/users/wishlist/${productId}/`, { method: 'DELETE' });
  }

  function mapApiProduct(product) {
    return {
      id: String(product.id),
      productId: product.id,
      title: product.name,
      price: Number(product.price),
      img: product.image_url || product.image || '',
      image_position: product.image_position || '50% 50%',
      image_zoom: product.image_zoom != null ? Number(product.image_zoom) : 1.0,
      category: (product.category || 'decor').toLowerCase(),
      desc: product.description || '',
      badge: product.is_new || product.isNew ? 'New' : '',
      avg_rating: product.avg_rating != null ? Number(product.avg_rating) : null,
      review_count: product.review_count != null ? Number(product.review_count) : 0,
    };
  }

  function mapWishlistItemToLocal(item) {
    const product = item.product || {};
    return {
      id: String(product.id),
      productId: product.id,
      title: product.name,
      imgSrc: product.image_url || product.image || '',
      basePrice: Number(product.price),
      wishlistItemId: item.id,
    };
  }

  function getLocalWishlist() {
    try {
      const items = JSON.parse(localStorage.getItem(STORAGE_KEYS.wishlist) || '[]');
      return Array.isArray(items) ? items : [];
    } catch (error) {
      return [];
    }
  }

  function setLocalWishlist(items) {
    localStorage.setItem(STORAGE_KEYS.wishlist, JSON.stringify(items));
  }

  async function loadWishlistCache() {
    if (isLoggedIn()) {
      try {
        const items = await fetchWishlist();
        return items.map(mapWishlistItemToLocal);
      } catch (error) {
        console.warn('Could not load server wishlist:', error);
        return [];
      }
    }
    return getLocalWishlist();
  }

  function isProductWishlisted(productId, wishlistItems) {
    const id = String(productId);
    return wishlistItems.some(
      (item) => String(item.productId || item.id) === id || String(item.id) === id
    );
  }

  async function toggleWishlist(product) {
    if (!isLoggedIn()) {
      showAuthModal("To save these curated clay pieces to your wishlist, please sign in or create an artisan account.");
      throw new Error("Authentication required");
    }
    const productId = Number(product.productId || product.id);
    if (!productId) {
      throw new Error('This item is not linked to a live product yet.');
    }

    if (isLoggedIn()) {
      const current = await fetchWishlist();
      const exists = current.some((item) => item.product?.id === productId);
      if (exists) {
        await removeFromWishlist(productId);
        return false;
      }
      await addToWishlist(productId);
      return true;
    }

    const local = getLocalWishlist();
    const id = String(product.id || productId);
    const index = local.findIndex(
      (item) => String(item.id) === id || String(item.productId) === String(productId)
    );

    if (index > -1) {
      local.splice(index, 1);
      setLocalWishlist(local);
      return false;
    }

    local.push({
      id,
      productId,
      imgSrc: product.img || product.imgSrc || '',
      title: product.title || product.name,
      basePrice: Number(product.price || product.basePrice),
    });
    setLocalWishlist(local);
    return true;
  }

  async function syncGuestWishlistToServer() {
    if (!isLoggedIn()) return;
    const local = getLocalWishlist();
    if (!local.length) return;

    for (const item of local) {
      const productId = Number(item.productId || item.id);
      if (!productId) continue;
      try {
        await addToWishlist(productId);
      } catch (error) {
        // Ignore duplicates or unavailable products.
      }
    }
    setLocalWishlist([]);
  }

  // ── Cart API helpers ──────────────────────────────────────────────────────

  let _cachedCartCount = 0;
  let _cartRefreshPromise = null;

  async function fetchCart() {
    return request('/cart/');
  }

  function trackItems(event, items) {
    if (!window.gtag || !items.length) return;
    try {
      const value = items.reduce((sum, item) => sum + item.price * item.quantity, 0);
      if (Number.isFinite(value)) window.gtag('event', event, {
        currency: 'INR', value: Number(value.toFixed(2)), items
      });
    } catch (error) { console.warn('Analytics unavailable'); }
  }

  async function addToCart(productId, quantity = 1, purchaseOption = 'individual') {
    if (!isLoggedIn()) {
      showAuthModal("To add beautiful handcrafted pieces to your bag, please sign in or create an artisan account.");
      throw new Error("Authentication required");
    }
    const cart = await request('/cart/add/', {
      method: 'POST',
      body: JSON.stringify({
        product_id: Number(productId),
        quantity: Number(quantity) || 1,
        purchase_option: purchaseOption
      }),
    });
    _cachedCartCount = cart.item_count || 0;
    const line = cart.items?.find(i => String(i.product_id) === String(productId) && i.purchase_option === purchaseOption);
    if (line) trackItems('add_to_cart', [{
      item_id: String(productId), item_name: line.product_name, item_variant: purchaseOption,
      price: Number(line.price), quantity: Number(quantity) || 1
    }]);
    return cart;
  }

  async function updateCartItem(itemId, quantity) {
    if (!isLoggedIn()) {
      showAuthModal("To manage your bag, please sign in or create an artisan account.");
      throw new Error("Authentication required");
    }
    if (quantity <= 0) {
      return removeCartItem(itemId);
    }
    const result = await request(`/cart/items/${itemId}/`, {
      method: 'PATCH',
      body: JSON.stringify({ quantity }),
    });
    // Re-fetch full cart to get accurate item_count
    const cart = await fetchCart();
    _cachedCartCount = cart.item_count || 0;
    return result;
  }

  async function removeCartItem(itemId) {
    if (!isLoggedIn()) {
      showAuthModal("To manage your bag, please sign in or create an artisan account.");
      throw new Error("Authentication required");
    }
    await request(`/cart/items/${itemId}/delete/`, { method: 'DELETE' });
    const cart = await fetchCart();
    _cachedCartCount = cart.item_count || 0;
    return cart;
  }

  async function clearCart() {
    await request('/cart/clear/', { method: 'POST' });
    _cachedCartCount = 0;
  }

  async function mergeGuestCart(sessionId) {
    const cart = await request('/cart/merge/', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId }),
    });
    _cachedCartCount = cart.item_count || 0;
    return cart;
  }

  /**
   * Map an API cart item to the legacy localStorage shape so existing
   * render functions continue to work.
   */
  function mapCartItemToLegacy(item) {
    return {
      id: String(item.product_id),
      productId: item.product_id,
      title: item.product_name + (item.purchase_option === 'set' ? ' (Set)' : ''),
      basePrice: Number(item.price),
      qty: item.quantity,
      imgSrc: '', // will be enriched by caller if needed
      cartItemId: item.id,
      stock: item.stock,
      purchaseOption: item.purchase_option,
    };
  }

  /**
   * Fetch the server cart and return items in legacy shape.
   * Falls back to an empty array on network errors.
   */
  async function getCartItemsLegacy() {
    try {
      const cart = await fetchCart();
      _cachedCartCount = cart.item_count || 0;
      return (cart.items || []).map(mapCartItemToLegacy);
    } catch (error) {
      console.warn('Could not load server cart:', error);
      return [];
    }
  }

  async function getCartCount() {
    try {
      const cart = await fetchCart();
      _cachedCartCount = cart.item_count || 0;
    } catch (error) {
      // Return last-known cached count on error
    }
    return _cachedCartCount;
  }

  async function updateBadges() {
    const cartCountEl = document.getElementById('cart-count');
    const wishCountEl = document.getElementById('wishlist-count');
    const mobileCartBadge = document.querySelector('.cart-count-badge');
    const mobileWishBadge = document.querySelector('.wishlist-count-badge');

    // Fire-and-forget cart count refresh (don't block rendering)
    _cartRefreshPromise = getCartCount();
    const cartTotal = _cachedCartCount;

    if (cartCountEl) {
      cartCountEl.innerText = cartTotal;
      cartCountEl.style.opacity = cartTotal > 0 ? '1' : '0';
    }
    if (mobileCartBadge) {
      mobileCartBadge.innerText = cartTotal;
      mobileCartBadge.style.opacity = cartTotal > 0 ? '1' : '0';
    }

    let wishlistItems = [];
    try {
      wishlistItems = await loadWishlistCache();
    } catch (error) {
      wishlistItems = getLocalWishlist();
    }

    if (wishCountEl) {
      wishCountEl.innerText = wishlistItems.length;
      wishCountEl.style.opacity = wishlistItems.length > 0 ? '1' : '0';
    }
    if (mobileWishBadge) {
      mobileWishBadge.innerText = wishlistItems.length;
      mobileWishBadge.style.opacity = wishlistItems.length > 0 ? '1' : '0';
    }

    document.querySelectorAll('.product-card').forEach((card) => {
      const productId = card.getAttribute('data-product-id') || card.getAttribute('data-id');
      const btn = card.querySelector('.quick-save-btn');
      if (!btn || !productId) return;
      if (isProductWishlisted(productId, wishlistItems)) {
        btn.classList.add('saved');
      } else {
        btn.classList.remove('saved');
      }
    });

    // Await the background cart refresh so next read is up-to-date
    if (_cartRefreshPromise) {
      await _cartRefreshPromise;
      _cartRefreshPromise = null;
      // Update badge text now that we have the fresh count
      if (cartCountEl) {
        cartCountEl.innerText = _cachedCartCount;
        cartCountEl.style.opacity = _cachedCartCount > 0 ? '1' : '0';
      }
      if (mobileCartBadge) {
        mobileCartBadge.innerText = _cachedCartCount;
        mobileCartBadge.style.opacity = _cachedCartCount > 0 ? '1' : '0';
      }
    }

    return { cartTotal: _cachedCartCount, wishlistCount: wishlistItems.length, wishlistItems };
  }

  function wireAccountNav(root = document) {
    root.querySelectorAll('[data-account-link]').forEach((link) => {
      const auth = getAuth();
      const loggedOutHref = link.dataset.accountHrefLoggedOut || 'login.html';
      const loggedInHref = link.dataset.accountHrefLoggedIn || 'account.html';
      const dest = auth?.user ? loggedInHref : loggedOutHref;

      if (link.classList.contains('nav-route')) {
        link.setAttribute('data-target', dest);
      } else {
        link.setAttribute('href', dest);
      }

      if (auth?.user) {
        link.setAttribute('title', 'My account');
        link.classList.add('is-logged-in');
        if (link.dataset.accountLabelLoggedIn) {
          link.textContent = link.dataset.accountLabelLoggedIn;
        }
      } else {
        link.setAttribute('title', 'Sign in or create account');
        link.classList.remove('is-logged-in');
        if (link.dataset.accountLabelLoggedOut) {
          link.textContent = link.dataset.accountLabelLoggedOut;
        }
      }
    });
  }

  async function buildProductMap() {
    const products = await fetchProducts();
    const map = new Map();
    products.forEach((product) => {
      map.set(normalize(product.name), product);
    });
    return map;
  }

  async function buildOrderItems(cartData) {
    if (!Array.isArray(cartData) || cartData.length === 0) {
      throw new Error('Your bag is empty.');
    }

    const products = await fetchProducts();
    const byId = new Map(products.map((product) => [String(product.id), product]));
    const byName = new Map(products.map((product) => [normalize(product.name), product]));

    return cartData.map((line) => {
      const product =
        (line.productId != null && byId.get(String(line.productId))) ||
        (line.id != null && byId.get(String(line.id))) ||
        (line.title && byName.get(normalize(line.title)));

      if (!product) {
        throw new Error(
          `We could not match "${line.title || line.id}" to a live product. Refresh and try again.`
        );
      }

      return {
        product_id: product.id,
        purchase_option: line.purchaseOption || 'individual',
        quoted_price: Number(line.basePrice).toFixed(2),
        quantity: Number(line.qty) || 1,
      };
    });
  }

  async function submitCheckoutOrder(form, cartData, quotedShipping) {
    const items = await buildOrderItems(cartData);
    const paymentMethod = form.querySelector('input[name="payment"]:checked')?.value || 'cod';

    return submitOrder({
      contact_email: form.querySelector('[name="contact_email"]').value.trim(),
      contact_phone: form.querySelector('[name="contact_phone"]').value.trim(),
      quoted_shipping: quotedShipping,
      shipping_first_name: form.querySelector('[name="shipping_first_name"]').value.trim(),
      shipping_last_name: form.querySelector('[name="shipping_last_name"]').value.trim(),
      shipping_address_line_1: form.querySelector('[name="shipping_address_line_1"]').value.trim(),
      shipping_address_line_2: form.querySelector('[name="shipping_address_line_2"]')?.value.trim() || '',
      shipping_city: form.querySelector('[name="shipping_city"]').value.trim(),
      shipping_state: form.querySelector('[name="shipping_state"]').value.trim(),
      shipping_pincode: form.querySelector('[name="shipping_pincode"]').value.trim(),
      payment_method: paymentMethod,
      items,
    });
  }

  function wireNewsletterForms(root = document) {
    root.querySelectorAll('.news-input-group').forEach((group) => {
      const input = group.querySelector('.news-input');
      const btn = group.querySelector('.news-btn');
      if (!input || !btn || btn.dataset.apiWired === 'true') return;

      btn.dataset.apiWired = 'true';
      btn.addEventListener('click', async (event) => {
        event.preventDefault();
        const email = input.value.trim();
        if (!email) return;

        const original = btn.innerText;
        btn.innerText = 'Joining...';
        btn.disabled = true;

        try {
          await subscribeNewsletter(email);
          input.value = '';
          if (typeof window.showToast === 'function') {
            window.showToast('Welcome to the studio circle!');
          }
        } catch (error) {
          if (typeof window.showToast === 'function') {
            window.showToast(error.message || 'Could not subscribe right now.');
          }
        } finally {
          btn.innerText = original;
          btn.disabled = false;
        }
      });
    });
  }

  function formatMoney(value) {
    return '₹' + Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 });
  }

  function formatOrderStatus(status) {
    return String(status || '')
      .replace(/_/g, ' ')
      .replace(/\b\w/g, (char) => char.toUpperCase());
  }

  function formatWorkshopDate(dateStr, timeStr) {
    if (!dateStr) return '';
    const date = new Date(`${dateStr}T${timeStr || '00:00:00'}`);
    if (Number.isNaN(date.getTime())) return dateStr;
    return date.toLocaleString('en-IN', {
      weekday: 'short',
      day: 'numeric',
      month: 'short',
      hour: 'numeric',
      minute: '2-digit',
    });
  }

  // ── Reviews API helpers ───────────────────────────────────────────────────

  /**
   * Render star rating HTML (supports half-stars).
   * @param {number|null} rating  e.g. 4.5, 3.0, null
   * @param {object} [opts]
   * @param {boolean} [opts.showCount]  append " (24)" after stars
   * @param {number} [opts.count]       review count
   * @param {string} [opts.size]        'sm' | 'md' | 'lg' (default 'sm')
   * @param {boolean} [opts.clickable]  show "Write a review" / "No reviews yet" fallback
   * @returns {string} HTML string
   */
  function renderStars(rating, opts = {}) {
    const { showCount, count, size = 'sm', clickable } = opts;
    const countVal = count != null ? Number(count) : 0;
    const ratingVal = rating != null ? Number(rating) : null;

    if (ratingVal == null && !clickable) {
      return `<span class="star-rating star-rating--${size} star-rating--empty">No reviews yet</span>`;
    }

    if (ratingVal == null && clickable) {
      return `<span class="star-rating star-rating--${size} star-rating--empty">No reviews yet</span>`;
    }

    let html = `<span class="star-rating star-rating--${size}">`;
    const full = Math.floor(ratingVal);
    const half = ratingVal - full >= 0.25 && ratingVal - full < 0.75;
    const showFullStar = ratingVal - full >= 0.75;

    for (let i = 0; i < 5; i++) {
      if (i < full) {
        html += `<svg class="star-icon star-icon--full" viewBox="0 0 24 24"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/></svg>`;
      } else if (i === full && half) {
        html += `<svg class="star-icon star-icon--half" viewBox="0 0 24 24"><defs><linearGradient id="half-grad"><stop offset="50%" stop-color="currentColor"/><stop offset="50%" stop-color="transparent" stop-opacity="0.3"/></linearGradient></defs><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z" fill="url(#half-grad)" stroke="currentColor" stroke-width="0.5"/></svg>`;
      } else if (i === full && showFullStar) {
        html += `<svg class="star-icon star-icon--full" viewBox="0 0 24 24"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/></svg>`;
      } else {
        html += `<svg class="star-icon star-icon--empty" viewBox="0 0 24 24"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/></svg>`;
      }
    }

    html += `</span>`;

    if (showCount && countVal > 0) {
      html += ` <span class="review-count-text">(${countVal})</span>`;
    }

    return html;
  }

  async function fetchProductReviews(productId, page = 1, pageSize = 5) {
    return request(`/products/${productId}/reviews/?page=${page}&page_size=${pageSize}`);
  }

  async function fetchReviewSummary(productId) {
    return request(`/products/${productId}/reviews/summary/`);
  }

  async function submitReview(productId, { rating, title, comment }) {
    return request(`/products/${productId}/reviews/`, {
      method: 'POST',
      body: JSON.stringify({ rating, title: title || '', comment: comment || '' }),
    });
  }

  async function fetchProductQuestions(productId) {
    return request(`/products/${productId}/questions/`);
  }

  async function submitProductQuestion(productId, { askerName, question }) {
    return request(`/products/${productId}/questions/`, {
      method: 'POST',
      body: JSON.stringify({
        asker_name: askerName || 'Anonymous',
        question: question || '',
      }),
    });
  }

  async function answerProductQuestion(productId, questionId, { answerText }) {
    return request(`/products/${productId}/questions/${questionId}/answer/`, {
      method: 'PATCH',
      body: JSON.stringify({ answer_text: answerText || '' }),
    });
  }

  async function deleteProductQuestion(productId, questionId) {
    return request(`/products/${productId}/questions/${questionId}/answer/`, {
      method: 'DELETE',
    });
  }
  
  function updateNavLinks() {
    const isLoggedIn = window.UdaanAPI?.isLoggedIn();
    const signinLink = document.getElementById('nav-signin-link');
    const signupLink = document.getElementById('nav-signup-link');

    if (isLoggedIn) {
        if (signinLink) {
            signinLink.innerText = 'Account';
            signinLink.href = '/account';
            signinLink.classList.add('is-logged-in');
        }
        if (signupLink) {
            signupLink.innerText = 'My Account';
            signupLink.href = '/account';
        }
    } else {
        // This part ensures that if they logout, it switches back to Sign In
        if (signinLink) {
            signinLink.innerText = 'Sign In';
            signinLink.href = '/login';
            signinLink.classList.remove('is-logged-in');
        }
    }
}

// Run it immediately
document.addEventListener('DOMContentLoaded', updateNavLinks);
// Run it again after a slight delay just in case the API is slow to initialize
window.addEventListener('load', updateNavLinks);

  function wireSiteSearchForms(root = document) {
    root.querySelectorAll('[data-site-search]').forEach((form) => {
      if (form.dataset.searchWired === 'true') return;
      form.dataset.searchWired = 'true';

      const input = form.querySelector('input[type="search"], input[name="q"]');
      if (!input) return;

      form.addEventListener('submit', (event) => {
        event.preventDefault();
        const q = input.value.trim();
        if (q.length < 2) {
          if (typeof window.showToast === 'function') {
            window.showToast('Type at least 2 characters to search.');
          }
          return;
        }
        window.location.href = `search.html?q=${encodeURIComponent(q)}`;
      });
    });
  }

  // ── Google Sign-In global helpers ───────────────────────────────────────

  /**
   * Default credential callback — used on pages other than /login.
   * Overridden by login.html with a page-specific handler that manipulates
   * form buttons and shows inline errors.
   */
  function recoveringPassword() {
    return /^\/(?:forgot|reset)-password(?:\.html)?\/*$/i.test(window.location.pathname);
  }

  window.handleGoogleCredentialResponse = async function (response) {
    if (recoveringPassword()) return;
    const idToken = response.credential;
    if (!idToken) {
      console.error('Google sign-in did not return a credential.');
      return;
    }

    try {
      await window.UdaanAPI.googleLogin(idToken);
      if (typeof window.showToast === 'function') {
        window.showToast('Signed in with Google!');
      }
      // Redirect to account after a short delay
      setTimeout(() => { if (!recoveringPassword()) window.location.href = '/account'; }, 800);
    } catch (error) {
      console.error('Google sign-in failed:', error);
      if (typeof window.showToast === 'function') {
        window.showToast(error.message || 'Google sign-in failed.');
      }
    }
  };

  /**
   * Called by the GIS SDK once it has loaded (via the `onload` query param
   * on the script tag).  Initialises the Google One-Tap / Sign-In button on
   * pages that include the #googleSignInDiv container.
   */
  window.onGoogleLibraryLoad = function () {
    if (recoveringPassword()) return;
    const clientIdMeta = document.querySelector('meta[name="google-signin-client_id"]');
    const clientId = (clientIdMeta && clientIdMeta.content) || 'YOUR_GOOGLE_CLIENT_ID';

    const sdk = window.google?.accounts?.id;
    if (!sdk || !clientId || clientId === 'YOUR_GOOGLE_CLIENT_ID') return;

    // GIS and the React route can finish in either order.
    if (!window.fwaGoogleInitialized) {
      sdk.initialize({
        client_id: clientId,
        callback: response => { if (!recoveringPassword()) window.handleGoogleCredentialResponse(response); },
        auto_select: false,
        context: 'signin',
      });
      window.fwaGoogleInitialized = true;
    }
    const btnContainer = document.getElementById('googleSignInDiv');
    if (btnContainer && !btnContainer.dataset.googleRendered) {
      google.accounts.id.renderButton(btnContainer, {
        theme: 'outline',
        size: 'large',
        text: 'continue_with',
        shape: 'rectangular',
        width: btnContainer.offsetWidth > 300 ? 300 : btnContainer.offsetWidth,
      });
      btnContainer.dataset.googleRendered = 'true';
    }
    if (!window.fwaGooglePrompted && !window.UdaanAPI?.isLoggedIn()) {
      window.fwaGooglePrompted = true;
      sdk.prompt();
    }
  };

  // ── End Google Sign-In ──────────────────────────────────────────────────

  // ── Mobile Navigation Drawer Implementation ─────────────────────────────────
  function wireMobileNavigation(root = document) {
    const nav = root.querySelector('nav#main-nav') || root.querySelector('nav');
    if (!nav) return;

    // Check if hamburger button is already there to prevent duplicate icons
    if (nav.querySelector('.mobile-hamburger-btn')) return;

    // 1. Create mobile hamburger button
    const hamburger = document.createElement('button');
    hamburger.className = 'mobile-hamburger-btn';
    hamburger.setAttribute('aria-label', 'Toggle Navigation');
    hamburger.innerHTML = `
      <span class="hamburger-line line-1"></span>
      <span class="hamburger-line line-2"></span>
      <span class="hamburger-line line-3"></span>
    `;

    // Insert hamburger into .nav-actions
    const navActions = nav.querySelector('.nav-actions');
    if (navActions) {
      navActions.appendChild(hamburger);
    } else {
      nav.appendChild(hamburger);
    }

    // 2. Create mobile drawer overlay
    const overlay = document.createElement('div');
    overlay.className = 'mobile-drawer-overlay';
    overlay.innerHTML = `
      <div class="mobile-drawer">
        <div class="mobile-drawer-header">
          <a href="/" class="logo-fusion mobile-logo nav-route" data-target="/"><span class="english-part">FUN WITH </span><span class="hindi-char">Art</span></a>
          <button class="mobile-drawer-close" aria-label="Close menu">✕</button>
        </div>
        <div class="mobile-drawer-links">
          <a href="/" class="mobile-nav-link nav-route" data-target="/">Home</a>
          <a href="/collection" class="mobile-nav-link nav-route" data-target="/collection">Collection</a>
          <a href="/studio" class="mobile-nav-link nav-route" data-target="/studio">Studio</a>
          <a href="/blogs" class="mobile-nav-link nav-route" data-target="/blogs">Blogs</a>
          <hr class="mobile-drawer-divider" />
          <a href="/wishlist" class="mobile-nav-link nav-route mobile-wishlist-link" data-target="/wishlist">
            <span>Wishlist</span>
            <span class="mobile-badge-count wishlist-count-badge">0</span>
          </a>
          <a href="/cart" class="mobile-nav-link nav-route mobile-cart-link" data-target="/cart">
            <span>Your Bag</span>
            <span class="mobile-badge-count cart-count-badge">0</span>
          </a>
          <hr class="mobile-drawer-divider" />
          <a href="/login" class="mobile-nav-link nav-route mobile-auth-link" data-account-link data-target="/login" data-account-href-logged-out="/login" data-account-href-logged-in="/account" data-account-label-logged-out="Sign In / Register" data-account-label-logged-in="My Account">Sign In</a>
        </div>
      </div>
    `;

    // Append overlay outside of the nav bar (prevents fixed positioning containing block bugs caused by backdrop-filter on nav),
    // but still inside root (e.g. .legacy-page-content) so dynamic click intercept works!
    const appendTarget = root === document ? document.body : root;
    appendTarget.appendChild(overlay);

    const closeBtn = overlay.querySelector('.mobile-drawer-close');
    const drawerLinks = overlay.querySelectorAll('.mobile-nav-link');

    function toggleMenu(e) {
      if (e) {
        e.stopPropagation();
        e.preventDefault();
      }
      const isOpen = overlay.classList.toggle('active');
      hamburger.classList.toggle('active', isOpen);
      document.body.classList.toggle('drawer-open', isOpen);
    }

    function closeMenu() {
      overlay.classList.remove('active');
      hamburger.classList.remove('active');
      document.body.classList.remove('drawer-open');
    }

    hamburger.addEventListener('click', toggleMenu);
    closeBtn.addEventListener('click', toggleMenu);
    overlay.addEventListener('click', (e) => {
      if (e.target === overlay) {
        closeMenu();
      }
    });

    drawerLinks.forEach((link) => {
      link.addEventListener('click', () => {
        closeMenu();
      });
    });

    // Wire auth link inside overlay
    wireAccountNav(overlay);
    
    // Sync badges
    updateBadges();
  }

  function showFirstOrderFreebieModal() {
    if (!['/', '/collection', '/about'].includes(location.pathname) ||
        document.getElementById('fwa-welcome-gift-modal')) return;
    if (sessionStorage.getItem(cartNoticeKey) || sessionStorage.getItem('fwa_welcome_freebie_seen')) return;

    // Create the overlay container
    const overlay = document.createElement('div');
    overlay.id = 'fwa-welcome-gift-modal';
    
    // Style with beautiful glassmorphism backdrop blur
    overlay.style.cssText = `
      position: fixed;
      top: 0;
      left: 0;
      width: 100vw;
      height: 100vh;
      background: rgba(42, 31, 26, 0.4);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      z-index: 999999;
      display: flex;
      align-items: center;
      justify-content: center;
      opacity: 0;
      transition: opacity 0.5s cubic-bezier(0.165, 0.84, 0.44, 1);
      padding: 20px;
    `;

    // Create card container
    const card = document.createElement('div');
    card.id = 'fwa-welcome-gift-card';
    
    // Add custom responsiveness styles for mobile phone users inside the style injection
    card.style.cssText = `
      background: #FAF6F0;
      border: 1px solid rgba(215, 168, 141, 0.35);
      border-radius: 32px;
      padding: 3.5rem 2.5rem;
      max-width: 500px;
      width: 100%;
      text-align: center;
      box-shadow: 0 30px 70px rgba(42, 31, 26, 0.18);
      transform: scale(0.9) translateY(30px);
      opacity: 0;
      transition: all 0.5s cubic-bezier(0.165, 0.84, 0.44, 1);
      position: relative;
      overflow: hidden;
      box-sizing: border-box;
    `;

    // Create a style element to handle custom media queries for mobile/tablet responsive layout without glitches
    const styleElement = document.createElement('style');
    styleElement.textContent = `
      @media (max-width: 480px) {
        #fwa-welcome-gift-card {
          padding: 2.5rem 1.5rem !important;
          border-radius: 24px !important;
          max-width: 92% !important;
        }
        #fwa-welcome-gift-title {
          font-size: 1.8rem !important;
          margin-bottom: 0.75rem !important;
        }
        #fwa-welcome-gift-desc {
          font-size: 0.9rem !important;
          line-height: 1.6 !important;
          margin-bottom: 2rem !important;
        }
        #fwa-welcome-gift-btn {
          padding: 0.9rem 2rem !important;
          font-size: 0.78rem !important;
        }
        #fwa-welcome-gift-close {
          top: 15px !important;
          right: 18px !important;
          font-size: 1.2rem !important;
        }
      }
    `;
    document.head.appendChild(styleElement);

    // Close button
    const closeBtn = document.createElement('button');
    closeBtn.id = 'fwa-welcome-gift-close';
    closeBtn.innerHTML = '✕';
    closeBtn.style.cssText = `
      position: absolute;
      top: 24px;
      right: 24px;
      background: none;
      border: none;
      font-size: 1.4rem;
      color: #8a776c;
      cursor: pointer;
      transition: color 0.3s;
      outline: none;
      width: 44px;
      height: 44px;
      display: flex;
      align-items: center;
      justify-content: center;
      border-radius: 50%;
    `;
    closeBtn.addEventListener('mouseenter', () => closeBtn.style.color = '#c47a5a');
    closeBtn.addEventListener('mouseleave', () => closeBtn.style.color = '#8a776c');
    closeBtn.onclick = closeModal;

    // Organic icon decoration
    const iconContainer = document.createElement('div');
    iconContainer.innerHTML = `
      <svg width="60" height="60" viewBox="0 0 80 100" fill="none" stroke="#c47a5a" stroke-width="2" style="margin-bottom: 1.25rem; display: inline-block;">
        <path d="M25 35 Q40 20 55 35 L58 70 Q40 88 22 70 Z" stroke-linecap="round" stroke-linejoin="round" />
        <ellipse cx="40" cy="32" rx="18" ry="6" />
        <path d="M32 50 Q40 58 48 50" stroke-width="1.5" stroke-linecap="round" />
      </svg>
    `;

    // Title
    const title = document.createElement('h2');
    title.id = 'fwa-welcome-gift-title';
    title.innerText = 'A Gift for Your First Piece';
    title.style.cssText = `
      font-family: 'Playfair Display', serif;
      font-style: italic;
      font-size: 2.3rem;
      color: #1f1410;
      margin-bottom: 0.85rem;
      font-weight: 700;
    `;

    // Description
    const desc = document.createElement('p');
    desc.id = 'fwa-welcome-gift-desc';
    desc.innerHTML = `Welcome to <strong>Fun With Art</strong>!<br><br>We craft minimalist, sustainable terracotta ceramics slow and by hand in our New Delhi studio.<br><br>To celebrate your first purchase, we will lovingly pack a <strong>complimentary handcrafted mini-pot or artisan welcome gift</strong> into your box. No coupon required!`;
    desc.style.cssText = `
      font-family: 'Lato', sans-serif;
      font-size: 0.98rem;
      color: #6b5e56;
      line-height: 1.65;
      margin-bottom: 2.25rem;
      letter-spacing: 0.2px;
    `;

    // CTA Button
    const btn = document.createElement('button');
    btn.id = 'fwa-welcome-gift-btn';
    btn.innerText = 'Explore the Collection';
    btn.style.cssText = `
      background: #c47a5a;
      color: #fff;
      border: none;
      padding: 1.05rem 2.25rem;
      border-radius: 50px;
      font-family: 'Syne', sans-serif;
      font-size: 0.8rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 1.5px;
      cursor: pointer;
      box-shadow: 0 4px 15px rgba(196, 122, 90, 0.25);
      transition: all 0.3s cubic-bezier(0.165, 0.84, 0.44, 1);
      width: 100%;
      box-sizing: border-box;
      outline: none;
    `;
    btn.addEventListener('mouseenter', () => {
      btn.style.background = '#6b3f30';
      btn.style.transform = 'translateY(-2px)';
      btn.style.boxShadow = '0 8px 24px rgba(107, 63, 48, 0.25)';
    });
    btn.addEventListener('mouseleave', () => {
      btn.style.background = '#c47a5a';
      btn.style.transform = 'translateY(0)';
      btn.style.boxShadow = '0 4px 15px rgba(196, 122, 90, 0.25)';
    });
    btn.onclick = () => {
      closeModal();
      // Ensure we navigate gracefully within the SPA or fallback
      setTimeout(() => {
        const navEl = document.querySelector('[data-target="collection.html"]');
        if (navEl) {
          navEl.click();
        } else {
          window.location.href = '/collection';
        }
      }, 300);
    };

    // Assemble modal card
    card.appendChild(closeBtn);
    card.appendChild(iconContainer);
    card.appendChild(title);
    card.appendChild(desc);
    card.appendChild(btn);
    overlay.appendChild(card);
    document.documentElement.appendChild(overlay);

    // Force reflow
    overlay.offsetHeight;

    // Fade in modal
    overlay.style.opacity = '1';
    card.style.opacity = '1';
    card.style.transform = 'scale(1) translateY(0)';
    
    // Prevent background scrolling/bouncing on mobile devices
    document.body.style.overflow = 'hidden';

    const previousFocus = document.activeElement;
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.setAttribute('aria-labelledby', title.id);
    closeBtn.setAttribute('aria-label', 'Close welcome offer');
    closeBtn.focus({preventScroll:true});
    overlay.addEventListener('keydown', event => {
      if (event.key === 'Escape') closeModal();
      if (event.key === 'Tab') {
        event.preventDefault();
        (document.activeElement === closeBtn ? btn : closeBtn).focus();
      }
    });

    function closeModal() {
      if (previousFocus?.isConnected) previousFocus.focus({preventScroll:true});
      // Mark as seen so they won't see it again during the session
      sessionStorage.setItem('fwa_welcome_freebie_seen', 'true');
      
      overlay.style.opacity = '0';
      card.style.opacity = '0';
      card.style.transform = 'scale(0.9) translateY(30px)';
      
      // Restore scrolling
      document.body.style.overflow = '';
      
      setTimeout(() => {
        overlay.remove();
      }, 500);
    }

    // Dismiss overlay by clicking outside the card
    overlay.addEventListener('click', (e) => {
      if (e.target === overlay) closeModal();
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    wireAccountNav();
    wireSiteSearchForms();
    wireMobileNavigation();
    updateBadges();

    if (restoreCartNotice()) return;
    // Trigger the beautiful welcome gift modal if not seen in session
    setTimeout(() => {
      showFirstOrderFreebieModal();
    }, window.location.pathname === '/' || window.location.pathname.endsWith('index.html') ? 6500 : 1500);
  });

  document.addEventListener('udaan:auth-change', () => {
    wireAccountNav(document);
    const mobileOverlay = document.querySelector('.mobile-drawer-overlay');
    if (mobileOverlay) {
      wireAccountNav(mobileOverlay);
    }
    updateBadges();
  });

  window.UdaanAPI = {
    apiBase,
    STORAGE_KEYS,
    normalize,
    request,
    healthCheck,
    fetchProducts,
    searchProducts,
    mapApiProduct,
    buildProductMap,
    buildOrderItems,
    submitCheckoutOrder,
    fetchBlogPosts,
    fetchBlogPost,
    checkDelivery,
    async shippingFee() {
      const quote = await request('/delivery-check/?quote=flat');
      const fee = Number(quote?.shipping_fee);
      if (quote?.currency !== 'INR' || quote.shipping_fee == null || !Number.isFinite(fee) || fee < 0) {
        throw new Error('Shipping quote unavailable');
      }
      return fee;
    },
    subscribeNewsletter,
    submitOrder,
    wireNewsletterForms,
    getAuth,
    setAuth,
    isLoggedIn,
    registerUser,
    loginUser,
    googleLogin,
    logoutUser,
    requestPasswordReset,
    confirmPasswordReset,
    fetchBlogPosts,
    fetchBlogPost,
    fetchCurrentUser,
    fetchCurrentProfile,
    updateCurrentUser,
    fetchOrders,
    fetchOrderPage,
    fetchAddresses,
    saveAddress,
    deleteAddress,
    fetchOrder,
    guestOrderLookup,
    fetchWorkshops,
    fetchWorkshop,
    initiateWorkshopPayment,
    verifyWorkshopPayment,
    initiateOrderPayment,
    verifyOrderPayment,
    fetchExchange,
    initiateExchangePayment,
    verifyExchangePayment,
    fetchMyBookings,
    fetchWishlist,
    addToWishlist,
    removeFromWishlist,
    getLocalWishlist,
    setLocalWishlist,
    loadWishlistCache,
    toggleWishlist,
    isProductWishlisted,
    syncGuestWishlistToServer,
    // Cart API
    fetchCart,
    trackItems,
    addToCart,
    updateCartItem,
    removeCartItem,
    clearCart,
    mergeGuestCart,
    getCartItemsLegacy,
    mapCartItemToLegacy,
    getCartCount,
    // Reviews API
    renderStars,
    fetchProductReviews,
    fetchReviewSummary,
    submitReview,
    fetchProductQuestions,
    submitProductQuestion,
    answerProductQuestion,
    deleteProductQuestion,
    // Badges
    updateBadges,
    wireAccountNav,
    wireSiteSearchForms,
    wireMobileNavigation,
    formatMoney,
    formatOrderStatus,
    formatWorkshopDate,
    showAuthModal,
  };
})();
