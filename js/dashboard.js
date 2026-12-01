document.addEventListener('DOMContentLoaded', async () => {
  const $ = id => document.getElementById(id);
  const grid = $('breadGrid'), modal = $('modal');
  const API = 'http://127.0.0.1:5000';
  const text = (id, value) => { $(id).textContent = value ?? 'Not recorded'; };
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const list = values => values?.length ? values.join(', ') : 'None recorded';
  const number = (v, unit) => v == null ? 'Not recorded' : `${v} ${unit}`;
  const image = (el, p) => {
    const raw = p.image || (p.imageName ? '../img/' + encodeURIComponent(p.imageName) : '');
    if (!raw) return;
    try { const u = new URL(raw, document.baseURI); if (['http:', 'https:'].includes(u.protocol)) el.style.backgroundImage = `url(${JSON.stringify(u.href)})`; } catch {}
  };
  async function get(path) {
    const r = await fetch(API + path, {credentials:'include', cache:'no-store'});
    if (r.status === 401) { location.replace('login.html'); throw Error('Login required'); }
    if (!r.ok) throw Error('Request failed: ' + r.status);
    return r.json();
  }
  let breads = [], favorites = new Set(), opener;
  function close() { modal.hidden = true; document.body.classList.remove('is-locked'); opener?.focus(); }
  modal.addEventListener('click', e => { if (e.target === modal || e.target.closest('[data-close]')) close(); });
  document.addEventListener('keydown', e => { if (!modal.hidden && e.key === 'Escape') close(); });
  grid.addEventListener('click', e => {
    const btn = e.target.closest('[data-id]'); if (!btn) return;
    const p = breads.find(b => String(b.id) === btn.dataset.id); if (!p) return;
    opener = btn; $('mImg').style.backgroundImage = ''; image($('mImg'), p);
    text('mCat',p.cat); text('mName',p.name); text('mPrice','Price not recorded'); text('mYield','');
    text('mDesc',p.desc); text('mKcal',number(p.kcal,'kcal')); text('mSugar',number(p.sugar,'g'));
    text('mSugarNote','Recorded value'); text('mServing',p.serving); text('mServingNote','');
    $('mWhy').replaceChildren(); const li = document.createElement('li'); li.textContent = 'Verification status: ' + (p.verify || 'Unknown') + (p.flag ? ' — recipe update flagged' : ''); $('mWhy').append(li);
    text('mIng',list(p.ingredients)); text('mAll',list(p.allergens) + '. Cross-contact: ' + (p.cross || 'Not recorded'));
    $('favBtn').disabled = true; text('favText',favorites.has(p.id) ? 'Saved favorite' : 'Favorites editing coming next');
    modal.hidden = false; document.body.classList.add('is-locked'); modal.querySelector('.modal_x').focus();
  });
  grid.textContent = 'Loading dashboard…';
  try {
    const data = await get('/api/auth/user/dashboard'); const u = data.user, p = data.preferences;
    text('firstName',u.first_name); text('userName',`${u.first_name} ${u.last_name}`); text('avatar',`${u.first_name?.[0] || ''}${u.last_name?.[0] || ''}`);
    favorites = new Set(data.favorite_ids);
    const groups = document.querySelectorAll('.prefs_grid .tags');
    [p.allergens,p.avoided_ingredients,p.bread_preferences].forEach((values,i) => { groups[i].replaceChildren(); for (const value of values.length ? values : ['None recorded']) { const tag = document.createElement('span'); tag.className = 'tag tag-grey'; tag.textContent = value; groups[i].append(tag); } });
    document.querySelector('.prefs_grid .pref:nth-child(2) h3').textContent = 'Ingredients to avoid';
    document.querySelector('.goals').textContent = 'Personalized nutrition matching not enabled.';
    const stats = document.querySelectorAll('.welcome_stats li'); stats[1].textContent = `${favorites.size} saved favorites`; stats[2].textContent = 'Catalog preview';
    const result = await get('/api/products'); breads = result.products;
    text('matchCount',`${breads.length} active products`);
    grid.innerHTML = breads.map(p => `<article class="bcard"><div class="bcard_img"><span class="badge">${esc(p.verify || 'Unknown verification')}</span></div><div class="bcard_body"><div class="bcard_meta"><span>${esc(p.cat || 'Uncategorized')}</span></div><h3>${esc(p.name)}</h3><p>${esc(p.desc || 'No description recorded')}</p><button class="bcard_btn" type="button" data-id="${esc(p.id)}">View Details →</button></div></article>`).join('');
    grid.querySelectorAll('.bcard_img').forEach((el,i) => image(el,breads[i]));
    if (!breads.length) grid.textContent = 'No active products available.';
  } catch (e) { grid.textContent = 'Unable to load dashboard. Check Flask and refresh.'; console.error(e); }
});
