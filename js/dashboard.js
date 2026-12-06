document.addEventListener('DOMContentLoaded', async () => {
  const $ = id => document.getElementById(id);
  const grid = $('breadGrid');
  const modal = $('modal');
  const API = window.LaFortunaAPI.base;

  const text = (id, value) => {
    const el = $(id);
    if (el) el.textContent = value ?? 'Not recorded';
  };

  const esc = value =>
    String(value ?? '').replace(/[&<>"']/g, c => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;'
    }[c]));

  const list = values => (values?.length ? values.join(', ') : 'None recorded');
  const number = (v, unit) => (v == null ? 'Not recorded' : `${v} ${unit}`);

  const image = (el, p) => {
    const raw = p.image || (p.imageName ? '../img/' + encodeURIComponent(p.imageName) : '');
    if (!raw) return;
    try {
      const u = new URL(raw, document.baseURI);
      if (['http:', 'https:'].includes(u.protocol)) {
        el.style.backgroundImage = `url(${JSON.stringify(u.href)})`;
      }
    } catch {}
  };

  async function request(path, options = {}) {
    const r = await fetch(API + path, {
      credentials: 'include',
      cache: 'no-store',
      ...options
    });
    if (r.status === 401) {
      location.replace('login.html');
      throw Error('Login required');
    }
    if (!r.ok) throw Error('Request failed: ' + r.status);
    return r.json();
  }

  let breads = [];
  let favorites = new Set();
  let currentModalProductId = null;
  let opener;

  const GOAL_LABELS = {
    low_calorie: 'Low Calorie',
    low_sugar: 'Low Sugar',
    high_protein: 'High Protein',
    high_fiber: 'High Fiber',
    low_fat: 'Low Fat',
    low_sodium: 'Low Sodium'
  };

  const formatGoal = id =>
    GOAL_LABELS[id] || id.replace(/_/g, ' ').replace(/\b\w/g, m => m.toUpperCase());

  function syncModalOffset() {
    const header = document.querySelector('.header');
    if (!header || !modal) return;
    const offset = Math.max(0, Math.round(header.getBoundingClientRect().bottom));
    modal.style.setProperty('--nav-offset', `${offset}px`);
  }

  function syncModalFavoriteUI(productId) {
    const favBtn = $('favBtn');
    if (!favBtn) return;
    const isFav = favorites.has(Number(productId));
    favBtn.disabled = false;
    favBtn.setAttribute('aria-pressed', String(isFav));
    const favIcon = $('favIcon');
    if (favIcon) favIcon.textContent = isFav ? '♥' : '♡';
    text('favText', isFav ? 'Saved in Favorites' : 'Add to Favorites');
  }

  function closeModal() {
    if (!modal) return;
    modal.hidden = true;
    document.body.classList.remove('is-locked');
    currentModalProductId = null;
    opener?.focus();
  }

  window.addEventListener('resize', () => {
    if (modal && !modal.hidden) syncModalOffset();
  });

  if (modal) {
    modal.addEventListener('click', e => {
      if (e.target === modal || e.target.closest('[data-close]')) closeModal();
    });
  }

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && modal && !modal.hidden) closeModal();
  });

  const favBtn = $('favBtn');
  if (favBtn) {
    favBtn.addEventListener('click', async () => {
      if (currentModalProductId == null) return;
      const productId = Number(currentModalProductId);
      const wasFav = favorites.has(productId);

      if (wasFav) favorites.delete(productId);
      else favorites.add(productId);

      syncModalFavoriteUI(productId);
      favBtn.disabled = true;

      try {
        const res = await request('/api/user/favorites/toggle', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ product_id: productId })
        });

        if (Array.isArray(res.favorite_ids)) {
          favorites = new Set(res.favorite_ids.map(Number));
        } else if (typeof res.favorited === 'boolean') {
          if (res.favorited) favorites.add(productId);
          else favorites.delete(productId);
        }
      } catch (err) {
        console.error('Failed to toggle favorite:', err);
        if (wasFav) favorites.add(productId);
        else favorites.delete(productId);
      } finally {
        syncModalFavoriteUI(productId);
      }
    });
  }

  if (grid) {
    grid.addEventListener('click', e => {
      const btn = e.target.closest('[data-id]');
      if (!btn) return;
      const p = breads.find(b => String(b.id) === btn.dataset.id);
      if (!p) return;

      opener = btn;
      currentModalProductId = Number(p.id);
      $('mImg').style.backgroundImage = '';
      image($('mImg'), p);
      text('mCat', p.cat);
      text('mName', p.name);
      text('mPrice', p.price != null ? `₱${Number(p.price).toFixed(2)}` : 'Price not recorded');
      text('mYield', p.match_score != null ? `• ${p.match_score}% Match` : '');
      text('mDesc', p.desc);
      text('mKcal', number(p.kcal, 'kcal'));
      text('mSugar', number(p.sugar, 'g'));
      text('mSugarNote', 'Recorded value');
      text('mServing', p.serving);
      text('mServingNote', '');

      const whyList = $('mWhy');
      whyList.replaceChildren();
      const reasons = Array.isArray(p.match_reasons) && p.match_reasons.length
        ? p.match_reasons
        : ['Verification status: ' + (p.verify || 'Unknown')];

      for (const reason of reasons) {
        const li = document.createElement('li');
        li.textContent = reason;
        whyList.append(li);
      }

      const verifyLi = document.createElement('li');
      verifyLi.textContent =
        'Verification status: ' + (p.verify || 'Unknown') + (p.flag ? ' — recipe update flagged' : '');
      whyList.append(verifyLi);

      text('mIng', list(p.ingredients));
      text('mAll', list(p.allergens) + '. Cross-contact: ' + (p.cross || 'Not recorded'));
      syncModalFavoriteUI(p.id);

      syncModalOffset();
      modal.hidden = false;
      document.body.classList.add('is-locked');
      modal.querySelector('.modal_x')?.focus();
    });
  }

  function renderTags(containerId, items, tagClass) {
    const box = $(containerId);
    if (!box) return;
    box.replaceChildren();
    const values = items?.length ? items : ['None recorded'];
    for (const val of values) {
      const span = document.createElement('span');
      span.className = `tag ${items?.length ? tagClass : 'tag-grey'}`;
      span.textContent = val;
      box.append(span);
    }
  }

  if (grid) grid.textContent = 'Finding La Fortuna breads tailored for you…';

  try {
    const [dashData, recResult, prefMeta] = await Promise.all([
      request('/api/user/dashboard'),
      request('/api/recommendations'),
      request('/api/user/preferences').catch(() => null)
    ]);

    const user = dashData.user;
    const prefs = prefMeta?.preferences || dashData.preferences || {};
    const allergens = prefs.allergens || [];
    const avoided = prefs.avoided_ingredients || prefs.disliked_ingredients || [];
    const preferredCats = prefs.bread_preferences || prefs.preferred_categories || [];
    const goals = prefs.dietary_goals || [];

    const hasExistingPrefs =
      allergens.length > 0 || avoided.length > 0 || preferredCats.length > 0 || goals.length > 0;
    const localSeen = user?.id && localStorage.getItem(`lf_onboarded_${user.id}`) === 'true';

    if (!prefs.onboarding_completed && !localSeen && !hasExistingPrefs) {
      location.replace('onboarding.html');
      return;
    }

    text('firstName', user.first_name);
    text('userName', `${user.first_name} ${user.last_name}`);
    text('avatar', `${user.first_name?.[0] || ''}${user.last_name?.[0] || ''}`);
    favorites = new Set((dashData.favorite_ids || []).map(Number));

    renderTags('prefAllergenTags', allergens, 'tag-red');
    renderTags('prefAvoidedTags', avoided, 'tag-grey');
    renderTags('prefBreadTags', preferredCats, 'tag-gold');

    const goalList = $('prefGoalList');
    if (goalList) {
      goalList.replaceChildren();
      if (goals.length) {
        for (const goalId of goals) {
          const row = document.createElement('div');
          const dt = document.createElement('dt');
          dt.textContent = formatGoal(goalId);
          const dd = document.createElement('dd');
          dd.textContent = 'ACTIVE';
          row.append(dt, dd);
          goalList.append(row);
        }
      } else {
        const empty = document.createElement('p');
        empty.className = 'goals-empty';
        empty.textContent = 'No nutrition goals selected yet.';
        goalList.append(empty);
      }
    }

    const totalSelected = allergens.length + avoided.length + preferredCats.length + goals.length;
    const isPersonalized = Boolean(recResult.is_personalized || totalSelected > 0);
    const stats = recResult.stats || {};

    const welcomeStats = document.querySelectorAll('.welcome_stats li');
    if (welcomeStats[1]) {
      welcomeStats[1].textContent = `${favorites.size} saved favorites`;
    }
    if (welcomeStats[2]) {
      welcomeStats[2].textContent =
        stats.excluded_count > 0
          ? `${stats.excluded_count} items excluded by your dietary filters`
          : isPersonalized
          ? `${totalSelected} dietary preferences active`
          : 'No dietary restrictions set';
    }

    const pill = document.querySelector('.rec_eyebrow .pill');
    if (pill) {
      pill.textContent = isPersonalized
        ? '✓ Tailored for your La Fortuna preferences'
        : 'Showing full fresh bread';
    }
    if (isPersonalized) {
      text('recTitle', 'Recommended Breads For You');
    }

    breads = recResult.recommendations || [];
    text(
      'matchCount',
      isPersonalized
        ? `${breads.length} personalized picks`
        : `${breads.length} fresh products`
    );

    if (!breads.length) {
      grid.textContent =
        'No bakeshop items match your current allergen and dietary filters. You can review your preferences in Profile Settings.';
      return;
    }

    grid.innerHTML = breads
      .map(b => {
        const badgeLabel =
          isPersonalized && b.match_score != null
            ? `${b.match_score}% Match`
            : b.verify || 'Verified';
        const reasonSnippet = b.primary_reason
          ? `<small style="display:block;color:#7a5600;font-weight:600;margin-bottom:8px;">✓ ${esc(b.primary_reason)}</small>`
          : '';
        return `
          <article class="bcard">
            <div class="bcard_img">
              <span class="badge">${esc(badgeLabel)}</span>
              ${b.sugar != null ? `<span class="sugar">${esc(b.sugar)}g sugar</span>` : ''}
            </div>
            <div class="bcard_body">
              <div class="bcard_meta">
                <span>${esc(b.cat || 'Uncategorized')}</span>
                ${b.kcal != null ? `<b>${esc(b.kcal)} kcal</b>` : ''}
              </div>
              <h3>${esc(b.name)}</h3>
              <p>${esc(b.desc || 'No description recorded')}</p>
              ${reasonSnippet}
              <button class="bcard_btn" type="button" data-id="${esc(b.id)}">View Details</button>
            </div>
          </article>`;
      })
      .join('');

    grid.querySelectorAll('.bcard_img').forEach((el, i) => image(el, breads[i]));
  } catch (e) {
    if (grid) grid.textContent = 'Unable to load dashboard. Check Flask and refresh.';
    console.error(e);
  }

  function applyNavUser(user) {
  if (!user) return;
  const fullName = `${user.first_name || ""} ${user.last_name || ""}`.trim();
  const initials = `${(user.first_name?.[0] || "").toUpperCase()}${(user.last_name?.[0] || "").toUpperCase()}` || "--";

  const userNameEl = document.getElementById("userName");
  const avatarEl = document.getElementById("avatar");
  const navAvatarImg = document.getElementById("navAvatarImg");

  if (userNameEl && fullName) userNameEl.textContent = fullName;
  if (avatarEl) avatarEl.textContent = initials;

  if (user.profile_image_url && navAvatarImg) {
    navAvatarImg.src = user.profile_image_url;
    navAvatarImg.hidden = false;
    if (avatarEl) avatarEl.hidden = true;
  } else if (navAvatarImg) {
    navAvatarImg.hidden = true;
    if (avatarEl) avatarEl.hidden = false;
  }
}
});