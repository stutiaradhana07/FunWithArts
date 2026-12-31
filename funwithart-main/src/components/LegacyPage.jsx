import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';

const FONT_HREF =
  'https://fonts.googleapis.com/css2?family=Playfair+Display:ital,wght@0,400;0,600;1,400;1,600&family=Syne:wght@400;700&family=Lato:wght@300;400;700&display=swap';

// ── Whitelist of app-internal path prefixes ──
const APP_ROUTES = [
  '/',
  '/account',
  '/orders',
  '/collection',
  '/cart',
  '/wishlist',
  '/checkout',
  '/contact',
  '/studio',
  '/login',
  '/forgot-password',
  '/reset-password',
  '/product',
  '/search',
  '/about',
  '/legal',
  '/support',
  '/success',
  '/settings',
  '/addresses',
  '/order-history',
  '/exchange',
  '/workshop-confirmation',
  '/blogs',
];

function normalizeAppPath(href) {
  if (!href) return '';
  try {
    const url = new URL(href, window.location.origin);
    let pathname = url.pathname;

    // Normalize .html before query or hash
    pathname = pathname.replace(/\.html?$/i, '');
    if (pathname === '/index' || pathname === '/legacy-index' || pathname === '') {
      pathname = '/';
    }
    return pathname + url.search + url.hash;
  } catch (err) {
    let clean = href.replace(/\.html(?=[?#]|$)/i, '');
    clean = clean.replace(/^\/(?:index|legacy-index)(?=[?#]|$)/i, '/');
    return clean;
  }
}

function isInternalAppLink(href) {
  if (!href) return false;
  const normalized = normalizeAppPath(href);
  const pathname = normalized.split(/[?#]/)[0];
  if (pathname === '/' || pathname === '') return true;
  return APP_ROUTES.some((route) => route !== '/' && (pathname === route || pathname.startsWith(route + '/')));
}

function shouldInterceptClick(target, href) {
  if (!href) return false;
  // Skip external links, anchors, mailto, tel, download, javascript, new-tab
  if (
    href.startsWith('http://') ||
    href.startsWith('https://') ||
    href.startsWith('mailto:') ||
    href.startsWith('tel:') ||
    href.startsWith('javascript:') ||
    href.startsWith('#')
  )
    return false;
  if (target && target !== '_self') return false;
  return isInternalAppLink(href);
}

function clearManagedNodes() {
  document.querySelectorAll(
    'style[data-legacy-style], link[data-legacy-link], script[data-legacy-script]'
  ).forEach((node) => node.remove());
  document.body.classList.remove('legacy-route-active');
}

function makeProductRouteSegment(productCard) {
  if (!productCard) return '';

  const slug = productCard.getAttribute('data-product-slug');
  if (slug) return slug;

  const liveId = productCard.getAttribute('data-product-id');
  if (liveId) return liveId;

  const title =
    productCard.querySelector('.product-title')?.textContent ||
    productCard.querySelector('h3')?.textContent ||
    '';

  if (title) {
    return title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '');
  }

  return productCard.getAttribute('data-id') || '';
}

function buildActiveProduct(productCard) {
  if (!productCard) return null;

  const title =
    productCard.querySelector('.product-title')?.textContent ||
    productCard.querySelector('h3')?.textContent ||
    '';

  const priceRaw =
    productCard.getAttribute('data-base-price') ||
    productCard.querySelector('.price')?.textContent?.replace(/[^\d.]/g, '') ||
    '0';

  return {
    id: productCard.getAttribute('data-product-id') || productCard.getAttribute('data-id') || '',
    slug: productCard.getAttribute('data-product-slug') || '',
    title,
    price: Number(priceRaw) || 0,
    desc: productCard.getAttribute('data-desc') || '',
    img: productCard.querySelector('.product-image, img')?.getAttribute('src') || '',
  };
}

function ensureLegacyFonts() {
  const existing = document.querySelector('link[data-legacy-fonts]');
  if (existing) return;
  const link = document.createElement('link');
  link.rel = 'stylesheet';
  link.href = FONT_HREF;
  link.dataset.legacyFonts = 'true';
  document.head.appendChild(link);
}

function injectLegacyLinks(doc, source) {
  doc.head.querySelectorAll('link[rel="stylesheet"]').forEach((linkTag) => {
    const href = linkTag.getAttribute('href');
    if (!href || href.includes('fonts.googleapis.com')) return;
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = href;
    link.dataset.legacyLink = source;
    if (linkTag.crossOrigin) {
      link.crossOrigin = linkTag.crossOrigin;
    }
    document.head.appendChild(link);
  });
}

export default function LegacyPage({ source, title }) {
  const ref = useRef(null);
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();
  const clickHandlerRef = useRef(null);

  useEffect(() => {
    if (!['account.html', 'addresses.html', 'checkout.html', 'success.html', 'orders.html',
          'order-history.html', 'settings.html', 'exchange.html', 'workshop-confirmation.html'].includes(source)) return;
    const owner = window.UdaanAPI?.getAuth()?.token;
    function verifyAccount() {
      if (owner !== window.UdaanAPI?.getAuth()?.token) {
        ref.current?.replaceChildren();
        window.location.reload();
      }
    }
    document.addEventListener('udaan:auth-change', verifyAccount);
    window.addEventListener('storage', verifyAccount);
    window.addEventListener('pageshow', verifyAccount);
    return () => {
      document.removeEventListener('udaan:auth-change', verifyAccount);
      window.removeEventListener('storage', verifyAccount);
      window.removeEventListener('pageshow', verifyAccount);
    };
  }, [source]);

  // ── Enhanced click interceptor (capture phase) ──
  useEffect(() => {
    const container = ref.current;
    if (!container) return;

    function handleClick(e) {
      let path = null;

      // 1. Check for <a> tag
      let anchor = e.target;
      while (anchor && anchor !== container && anchor.tagName !== 'A') {
        anchor = anchor.parentElement;
      }

      if (anchor && anchor.tagName === 'A') {
        const rawHref = anchor.getAttribute('href');
        const linkTarget = anchor.getAttribute('target');

        if (rawHref && !rawHref.startsWith('javascript:') && !rawHref.startsWith('#')) {
          try {
            // Resolve relative paths (e.g., "wishlist.html" → "/wishlist") BEFORE checking
            const resolved = new URL(rawHref, window.location.origin);
            const fullPath = resolved.pathname + resolved.search + resolved.hash;

            if (shouldInterceptClick(linkTarget, fullPath)) {
              path = fullPath;
            }
          } catch (err) {
            console.warn('Failed to parse URL:', rawHref, err);
          }
        }
      }

      // 2. Check for .view-link (product cards)
      if (!path) {
        const viewLink = e.target.closest('.view-link');
        if (viewLink) {
          const productCard = viewLink.closest('.product-card');
          const productId = makeProductRouteSegment(productCard);

          if (productId) {
            const product = buildActiveProduct(productCard);
            if (product) {
              localStorage.setItem('udaan_active_product', JSON.stringify(product));
            }
            path = `/product/${productId}`;
          }
        }
      }

      // 3. Check for data-target attribute (custom triggers)
      if (!path) {
        const dataTarget = e.target.closest('[data-target]');
        if (dataTarget) {
          const target = dataTarget.getAttribute('data-target');
          if (target && !target.startsWith('http')) {
            path = target;
          }
        }
      }

      if (path) {
        // Normalize path
        path = normalizeAppPath(path);
        if (!path.startsWith('/')) path = '/' + path;

        // Kill all legacy transition/wipe handlers
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();

        // True SPA navigation
        navigate(path);
        return;
      }
    }

    container.addEventListener('click', handleClick, true); // capture phase
    clickHandlerRef.current = handleClick;

    return () => {
      container.removeEventListener('click', clickHandlerRef.current, true);
    };
  }, [navigate, source]);

  useEffect(() => {
    let cancelled = false;
    const activeRafs = [];
    const originalRaf = window.requestAnimationFrame;
    const originalCancelRaf = window.cancelAnimationFrame;

    // Keep page scripts usable if the optional smooth-scroll CDN fails.
    if (!window.Lenis) {
      window.Lenis = class NativeScroll {
        on() {}
        off() {}
        raf() {}
        start() {}
        stop() {}
        destroy() {}
        scrollTo(target, options = {}) {
          const element = typeof target === 'string' ? document.querySelector(target) : target;
          if (typeof element === 'number') window.scrollTo(0, element);
          else element?.scrollIntoView?.();
          options.onComplete?.();
        }
      };
    }
    // Track original Lenis
    if (window.Lenis && !window.__original_lenis__) {
      window.__original_lenis__ = window.Lenis;
    }
    window.__active_lenis_instances__ = window.__active_lenis_instances__ || [];

    // Setup Lenis interceptor
    if (window.__original_lenis__) {
      window.Lenis = class InterceptedLenis extends window.__original_lenis__ {
        constructor(...args) {
          super(...args);
          this.__is_destroyed__ = false;
          window.__active_lenis_instances__.push(this);
        }
        raf(...args) {
          if (this.__is_destroyed__) return;
          return super.raf(...args);
        }
        destroy() {
          this.__is_destroyed__ = true;
          super.destroy();
        }
      };
    }

    // Setup requestAnimationFrame interceptor to auto-collect and clean up all loops
    window.requestAnimationFrame = (callback) => {
      const id = originalRaf((time) => {
        if (!cancelled) {
          callback(time);
        }
      });
      activeRafs.push(id);
      return id;
    };

    window.cancelAnimationFrame = (id) => {
      const idx = activeRafs.indexOf(id);
      if (idx > -1) activeRafs.splice(idx, 1);
      return originalCancelRaf(id);
    };

    async function loadPage() {
      setFailed(false);
      setLoading(true);
      clearManagedNodes();
      if (ref.current) {
        ref.current.innerHTML = '';
      }

      const response = await fetch(`/${source}`);
      if (!response.ok) throw new Error('Page unavailable');
      const html = await response.text();
      if (cancelled) return;

      const doc = new DOMParser().parseFromString(html, 'text/html');
      if (doc.getElementById('root') && !doc.body.innerText.trim()) throw new Error('Missing route asset');
      doc.querySelectorAll('img').forEach((image, index) => {
        image.decoding = 'async';
        if (index > 2 && !image.hasAttribute('loading')) image.loading = 'lazy';
      });
      document.title = doc.title || title || document.title;

      ensureLegacyFonts();
      injectLegacyLinks(doc, source);
      document.body.classList.add('legacy-route-active');

      doc.head.querySelectorAll('style').forEach((styleTag) => {
        const style = document.createElement('style');
        style.dataset.legacyStyle = source;
        style.textContent = styleTag.textContent;
        document.head.appendChild(style);
      });

      // Load all external scripts with src in order BEFORE mounting body or running inline scripts
      const externalScripts = Array.from(doc.querySelectorAll('script[src]'));
      for (const scriptTag of externalScripts) {
        if (cancelled) return;
        await new Promise((resolve) => {
          const src = scriptTag.getAttribute('src');
          if (!src) {
            resolve();
            return;
          }

          try {
            const resolvedSrc = new URL(src, window.location.origin).href;
            const alreadyExists = Array.from(document.querySelectorAll('script[src]')).some(
              (s) => {
                const sSrc = s.getAttribute('src');
                if (!sSrc) return false;
                try {
                  return new URL(sSrc, window.location.origin).href === resolvedSrc;
                } catch (_) {
                  return false;
                }
              }
            );
            if (alreadyExists) {
              resolve();
              return;
            }
          } catch (_) {}

          const script = document.createElement('script');
          script.src = src;
          script.dataset.legacyScript = source;
          if (scriptTag.async) script.async = true;
          if (scriptTag.defer) script.defer = true;
          
          script.onload = () => resolve();
          script.onerror = () => {
            console.error(`Failed to load external script: ${src}`);
            resolve();
          };
          document.body.appendChild(script);
        });
      }

      const bodyClone = doc.body.cloneNode(true);
      bodyClone.querySelectorAll('script').forEach((script) => script.remove());

      if (ref.current) {
        ref.current.innerHTML = bodyClone.innerHTML;
      }

      doc.body.querySelectorAll('script:not([src])').forEach((scriptTag) => {
        const script = document.createElement('script');
        script.dataset.legacyScript = source;
        if (scriptTag.textContent) {
          // Replace top-level const/let declarations with var to avoid "Identifier already declared" syntax errors during SPA transitions
          script.textContent = scriptTag.textContent.replace(/(?:^|;|\n|{)\s*(const|let)\s+/g, (match, type) => {
            return match.replace(type, 'var');
          });
        }
        document.body.appendChild(script);
      });

      if (ref.current && window.UdaanAPI) {
        window.UdaanAPI.wireNewsletterForms(ref.current);
        window.UdaanAPI.wireAccountNav(ref.current);
        window.UdaanAPI.wireSiteSearchForms(ref.current);
        window.UdaanAPI.wireMobileNavigation?.(ref.current);
        window.UdaanAPI.updateBadges();
      }

      setLoading(false);
    }

    loadPage().catch(() => {
      if (!cancelled) {
        setFailed(true);
        setLoading(false);
      }
    });

    return () => {
      cancelled = true;

      // Restore original requestAnimationFrame and cancel all pending animation frames
      window.requestAnimationFrame = originalRaf;
      window.cancelAnimationFrame = originalCancelRaf;
      activeRafs.forEach((id) => originalCancelRaf(id));

      // Destroy all active Lenis scroll managers created during this page session
      if (window.__active_lenis_instances__) {
        window.__active_lenis_instances__.forEach((instance) => {
          try {
            instance.destroy();
          } catch (e) {
            console.warn('Failed to destroy Lenis instance:', e);
          }
        });
        window.__active_lenis_instances__ = [];
      }

      // Restore original Lenis
      if (window.__original_lenis__) {
        window.Lenis = window.__original_lenis__;
      }

      clearManagedNodes();
      if (ref.current) {
        ref.current.innerHTML = '';
      }
    };
  }, [source, title]);


  return (
    <div className="legacy-page-shell">
      {loading && <span role="status" className="sr-only">Loading page…</span>}
      {failed && <section role="alert" className="page-recovery">
        <h1>We couldn’t load this page</h1><p>Check your connection and try again.</p>
        <button onClick={() => window.location.reload()}>Try again</button>
      </section>}
      <div ref={ref} aria-busy={loading} className="legacy-page-content" key={source} />
    </div>
  );
}
