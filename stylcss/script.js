// الساعة
function showTime() {
  const el = document.getElementById('currentTime');
  if (el) el.textContent = new Date().toUTCString();
}
showTime();
setInterval(showTime, 1000);

const bottomNavLinks = document.querySelectorAll('.bottom-nav-link');
let bottomNavLabelTimer;
function showBottomNavLabel(link) {
  window.clearTimeout(bottomNavLabelTimer);
  bottomNavLinks.forEach(item => item.classList.remove('is-active'));
  link.classList.add('is-active');
  bottomNavLabelTimer = window.setTimeout(() => link.classList.remove('is-active'), 1500);
}
const currentBottomNavLink = document.querySelector('.bottom-nav-link[aria-current="page"]');
if (currentBottomNavLink) showBottomNavLabel(currentBottomNavLink);

bottomNavLinks.forEach(link => link.addEventListener('click', () => {
  bottomNavLinks.forEach(item => item.removeAttribute('aria-current'));
  link.setAttribute('aria-current', 'location');
  showBottomNavLabel(link);
}));

// السلة (محفوظة في المتصفح)
const KEY = 'calsic-cart';
function readCart() {
  try {
    const c = JSON.parse(localStorage.getItem(KEY));
    return Array.isArray(c) ? c : [];
  } catch (e) { return []; }
}
function saveCart(cart) {
  try { localStorage.setItem(KEY, JSON.stringify(cart)); } catch (e) {}
  updateCount();
  // نطة صغيرة لعداد السلة
  document.querySelectorAll('.bag .count').forEach(el => {
    el.classList.remove('pop');
    void el.offsetWidth;
    el.classList.add('pop');
  });
}
function updateCount() {
  const n = readCart().reduce((s, i) => s + i.qty, 0);
  document.querySelectorAll('.count').forEach(el => el.textContent = n);
}
function addToCart(slug, color, size) {
  const cart = readCart();
  const found = cart.find(i => i.slug === slug && i.color === color && i.size === size);
  if (found) found.qty++;
  else cart.push({ slug, color, size, qty: 1 });
  saveCart(cart);
}
updateCount();

document.querySelectorAll('[data-add]').forEach(btn => btn.addEventListener('click', () => {
  addToCart(btn.dataset.add, btn.dataset.color, btn.dataset.size);
  btn.textContent = 'ADDED ✓';
  setTimeout(() => btn.textContent = 'ADD TO CART', 1200);
}));

// صفحة المنتج
function pick(buttons, chosen) {
  buttons.forEach(b => b.setAttribute('aria-pressed', b === chosen));
}
const swatches = document.querySelectorAll('.swatches button');
swatches.forEach(b => b.addEventListener('click', () => {
  pick(swatches, b);
  document.getElementById('stage').style.setProperty('--c', b.dataset.hex);
  document.getElementById('colorName').textContent = b.dataset.name;
}));
const sizes = document.querySelectorAll('.sizes button');
sizes.forEach(b => b.addEventListener('click', () => {
  pick(sizes, b);
  document.getElementById('msg').textContent = '';
}));
const addBtn = document.getElementById('addProduct');
if (addBtn) addBtn.addEventListener('click', () => {
  const size = document.querySelector('.sizes [aria-pressed="true"]');
  const msg = document.getElementById('msg');
  if (!size) { msg.textContent = 'Please select a size.'; return; }
  addToCart(addBtn.dataset.slug, document.getElementById('colorName').textContent, size.dataset.size);
  msg.innerHTML = 'Added to your bag. <a href="/checkout">Go to checkout</a>';
});

// صفحة الدفع
const list = document.getElementById('items');
if (list) {
  const money = n => '$' + n.toLocaleString('en-US');
  const el = (tag, text, cls) => {
    const e = document.createElement(tag);
    if (text) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  };
  const form = document.getElementById('orderForm');
  const place = document.getElementById('place');
  const status = document.getElementById('msg');
  let total = 0;
  let done = false;

  // نشيل من السلة أي منتج اتمسح أو اتخفى من لوحة التحكم
  function available(item) {
    const t = document.getElementById('art-' + item.slug);
    return t && JSON.parse(t.dataset.colors).some(c => c[0] === item.color);
  }
  saveCart(readCart().filter(available));

  function render() {
    list.innerHTML = '';
    let subtotal = 0;
    readCart().forEach((item, index) => {
      const t = document.getElementById('art-' + item.slug);
      const price = Number(t.dataset.price);
      subtotal += price * item.qty;
      const color = JSON.parse(t.dataset.colors).find(c => c[0] === item.color);
      const li = el('li');
      const thumb = el('div', '', 'thumb');
      thumb.style.setProperty('--c', color[1]);
      thumb.append(t.content.cloneNode(true));
      const text = el('div', '', 'desc');
      const remove = el('button', 'Remove', 'remove');
      remove.type = 'button';
      remove.onclick = () => { const c = readCart(); c.splice(index, 1); saveCart(c); status.textContent = ''; render(); };
      text.append(el('h3', t.dataset.name), el('p', money(price)),
        el('p', 'Color: ' + item.color, 'meta'), el('p', 'Size: ' + item.size), remove);
      li.append(thumb, text, el('span', 'x' + item.qty));
      list.append(li);
    });
    if (!subtotal) list.append(el('li', 'Your cart is empty.'));
    const ship = subtotal ? Number(document.querySelector('[name=ship]:checked').dataset.cost) : 0;
    total = subtotal + ship;
    document.getElementById('subtotal').textContent = money(subtotal);
    document.getElementById('shipping').textContent = money(ship);
    document.getElementById('total').textContent = money(total);
    place.disabled = !subtotal;
  }
  document.querySelectorAll('[name=ship]').forEach(r => r.addEventListener('change', render));

  // إرسال الطلب للسيرفر
  form.addEventListener('submit', async e => {
    e.preventDefault();
    if (done) return;
    place.disabled = true;
    status.textContent = 'Sending your order...';
    const body = Object.fromEntries(new FormData(form));
    body.items = readCart();
    body.total = total;
    try {
      const res = await fetch('/api/order', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      done = true;
      saveCart([]);
      form.reset();
      render();
      status.textContent = 'Thank you! Your order #' + data.order + ' has been received.';
    } catch (err) {
      status.textContent = err instanceof TypeError || err instanceof SyntaxError
        ? 'Could not send your order. Please try again.' : err.message;
      place.disabled = false;
    }
  });
  render();
}

// الكروت والفوتر بيظهروا مع النزول في الصفحة
const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
if (!calm && 'IntersectionObserver' in window) {
  const watcher = new IntersectionObserver(entries => {
    entries.filter(e => e.isIntersecting).forEach((entry, i) => {
      entry.target.style.opacity = '';
      entry.target.animate(
        [{ opacity: 0, transform: 'translateY(50px)' }, { opacity: 1, transform: 'translateY(0)' }],
        { duration: 700, delay: i * 130, easing: 'cubic-bezier(.2,.7,.2,1)', fill: 'backwards' }
      );
      watcher.unobserve(entry.target);
    });
  }, { threshold: 0.15 });
  document.querySelectorAll('.card, .more, .footer > *').forEach(el => {
    el.style.opacity = '0';
    watcher.observe(el);
  });
}
