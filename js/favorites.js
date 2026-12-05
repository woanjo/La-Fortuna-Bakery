const API = window.LaFortunaAPI.base;

let favoriteBreads = [];
let activeCategory = 'all';
let searchQuery = '';
let sortOrder = 'recent';
let currentModalBreadId = null;

const FALLBACK_IMG =
    "data:image/svg+xml;utf8," +
    encodeURIComponent(
        `<svg xmlns="http://www.w3.org/2000/svg" width="400" height="260" viewBox="0 0 400 260">
            <defs>
                <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0%" stop-color="#c79a63"/>
                    <stop offset="100%" stop-color="#7a4e2a"/>
                </linearGradient>
            </defs>
            <rect width="400" height="260" fill="url(#g)"/>
            <text x="50%" y="50%" dominant-baseline="middle" text-anchor="middle"
                  fill="#fff8f0" font-family="Georgia, serif" font-size="18" opacity="0.85">
                La Fortuna Bakeshop
            </text>
        </svg>`
    );

function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, c => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    }[c]));
}

function normalizeCategory(rawCat) {
    const c = String(rawCat || '').trim().toLowerCase();
    if (c.includes('hopia')) return 'hopia';
    if (c.includes('rice') || c.includes('glutinous')) return 'rice';
    if (c.includes('pastr')) return 'pastry';
    if (c.includes('bread')) return 'bread';
    return c || 'bread';
}

function resolveImage(p) {
    const raw = p.image || (p.imageName ? '../img/' + encodeURIComponent(p.imageName) : '');
    if (!raw) return FALLBACK_IMG;
    try {
        const u = new URL(raw, document.baseURI);
        if (['http:', 'https:'].includes(u.protocol)) return u.href;
    } catch {}
    return FALLBACK_IMG;
}

function mapFavoriteProduct(p, index) {
    const rawCat = p.cat || 'Uncategorized';
    const ingredientsArr = Array.isArray(p.ingredients)
        ? p.ingredients
        : (p.ingredients ? [String(p.ingredients)] : []);
    const allergensArr = Array.isArray(p.allergens)
        ? p.allergens
        : (p.allergens ? [String(p.allergens)] : []);

    const hasKcal = p.kcal != null && p.kcal !== '';
    const hasSugar = p.sugar != null && p.sugar !== '';
    const kcalVal = hasKcal ? Number(p.kcal) : null;
    const sugarVal = hasSugar ? Number(p.sugar) : null;

    return {
        id: String(p.id),
        name: p.name || 'Unnamed Bread',
        category: normalizeCategory(rawCat),
        categoryLabel: rawCat.toUpperCase(),
        modalCategory: rawCat,
        chineseTag: p.chinese_name || p.chineseName || p.zh || '',
        image: resolveImage(p),
        price: p.price != null ? `₱${Number(p.price).toFixed(2)}` : 'Price not recorded',
        yieldText: p.serving ? `/ ${p.serving}` : '',
        description: p.desc || 'No description recorded.',
        modalDescription: p.desc || 'No description recorded.',
        energy: kcalVal != null ? String(kcalVal) : 'N/A',
        energyUnit: kcalVal != null ? 'kcal' : '',
        caloriesNum: kcalVal != null ? kcalVal : Number.MAX_SAFE_INTEGER,
        kcalNote: p.serving ? `Per ${p.serving}` : 'Recorded value',
        sugar: sugarVal != null ? `${sugarVal}g` : 'N/A',
        sugarUnit: sugarVal != null ? 'per serving' : '',
        sugarNum: sugarVal != null ? sugarVal : Number.MAX_SAFE_INTEGER,
        sugarNote: 'Recorded value',
        sugarHighlight: sugarVal != null && sugarVal <= 5,
        fiber: p.fiber != null && p.fiber !== '' ? `${p.fiber}g` : 'N/A',
        protein: p.protein != null && p.protein !== '' ? `${p.protein}g` : 'N/A',
        serving: p.serving || 'Not recorded',
        servingNote: 'Recorded serving',
        allergensList: allergensArr.length ? allergensArr : ['None recorded'],
        allergenDetails:
            (allergensArr.length ? allergensArr.join(', ') : 'None recorded') +
            '. Cross-contact: ' +
            (p.cross || 'Not recorded'),
        ingredients: ingredientsArr.length ? ingredientsArr.join(', ') : 'None recorded',
        matchNote: `Verification status: ${p.verify || 'Unknown'}`,
        whyMatches: [
            'Verification status: ' +
                (p.verify || 'Unknown') +
                (p.flag ? ' — recipe update flagged' : '')
        ],
        savedDate: p.saved_date || 'Saved item',
        savedTimestamp: p.saved_at ? new Date(p.saved_at).getTime() : Date.now() - index * 1000
    };
}

function syncModalOffset() {
    const modal = document.getElementById('modal');
    const header = document.querySelector('.header');
    if (!modal || !header) return;
    const offset = Math.max(0, Math.round(header.getBoundingClientRect().bottom));
    modal.style.setProperty('--nav-offset', `${offset}px`);
}

async function apiRequest(path, options = {}) {
    const res = await fetch(API + path, {
        credentials: 'include',
        cache: 'no-store',
        ...options
    });
    if (res.status === 401) {
        location.replace('login.html');
        throw new Error('Login required');
    }
    if (!res.ok) throw new Error(`Request failed: ${res.status}`);
    return res.json();
}

document.addEventListener('DOMContentLoaded', async () => {
    setupEventListeners();

    const grid = document.getElementById('favoritesGrid');
    if (grid) {
        grid.innerHTML = `<p style="color:#6f5a5d; grid-column: 1 / -1;">Loading saved favorites...</p>`;
    }

    try {
        const [dashData, prodResult] = await Promise.all([
            apiRequest('/api/user/dashboard'),
            apiRequest('/api/products')
        ]);

        if (dashData?.user) {
            const u = dashData.user;
            const userNameEl = document.getElementById('userName');
            const avatarEl = document.getElementById('avatar');
            if (userNameEl) {
                userNameEl.textContent =
                    `${u.first_name || ''} ${u.last_name || ''}`.trim() || 'Member Profile';
            }
            if (avatarEl) {
                const initials = `${u.first_name?.[0] || ''}${u.last_name?.[0] || ''}` || '--';
                if (u.profile_image_url) {
                    avatarEl.innerHTML = `<img src="${esc(u.profile_image_url)}" alt="${esc(initials)}" onerror="this.parentElement.textContent='${esc(initials)}'">`;
                } else {
                    avatarEl.textContent = initials;
                }
            }
        }

        const favIds = new Set((dashData?.favorite_ids || []).map(String));
        const allProducts = prodResult?.products || [];
        favoriteBreads = allProducts
            .filter(p => favIds.has(String(p.id)))
            .map((p, i) => mapFavoriteProduct(p, i));

        renderFavorites();
    } catch (err) {
        console.error(err);
        if (grid) {
            grid.innerHTML = `<p style="color:#b3161c; grid-column: 1 / -1;">Unable to load favorites. Make sure Flask is running and refresh.</p>`;
        }
    }
});

function getCategoryIcon(category) {
    if (category === 'bread') {
        return `<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 11a4 4 0 0 1 4-4h8a4 4 0 0 1 4 4v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-5z"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>`;
    }
    if (category === 'hopia') {
        return `<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/></svg>`;
    }
    return `<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/></svg>`;
}

function updateCategoryCounts() {
    const counts = {
        all: favoriteBreads.length,
        bread: favoriteBreads.filter(b => b.category === 'bread' || b.category === 'breads').length,
        breads: favoriteBreads.filter(b => b.category === 'bread' || b.category === 'breads').length,
        hopia: favoriteBreads.filter(b => b.category === 'hopia').length,
        pastry: favoriteBreads.filter(b => b.category === 'pastry' || b.category === 'pastries').length,
        pastries: favoriteBreads.filter(b => b.category === 'pastry' || b.category === 'pastries').length,
        rice: favoriteBreads.filter(b => b.category === 'rice').length
    };

    document.querySelectorAll('.cat_pill').forEach(pill => {
        const cat = (pill.getAttribute('data-cat') || '').toLowerCase();
        if (!pill.dataset.baseLabel) {
            pill.dataset.baseLabel = pill.textContent.replace(/\s*\(\d+\)\s*$/, '').trim();
        }
        const count = Object.prototype.hasOwnProperty.call(counts, cat) ? counts[cat] : 0;
        pill.textContent = `${pill.dataset.baseLabel} (${count})`;
    });
}

function getFilteredFavorites() {
    const list = favoriteBreads.filter(item => {
        const matchesCat =
            activeCategory === 'all' ||
            item.category === activeCategory ||
            (activeCategory === 'breads' && item.category === 'bread') ||
            (activeCategory === 'bread' && item.category === 'breads') ||
            (activeCategory === 'pastries' && item.category === 'pastry') ||
            (activeCategory === 'pastry' && item.category === 'pastries');

        const matchesSearch =
            !searchQuery ||
            item.name.toLowerCase().includes(searchQuery) ||
            item.description.toLowerCase().includes(searchQuery) ||
            item.ingredients.toLowerCase().includes(searchQuery);

        return matchesCat && matchesSearch;
    });

    if (sortOrder === 'recent') {
        list.sort((a, b) => b.savedTimestamp - a.savedTimestamp);
    } else if (sortOrder === 'az') {
        list.sort((a, b) => a.name.localeCompare(b.name));
    } else if (sortOrder === 'cal-low') {
        list.sort((a, b) => a.caloriesNum - b.caloriesNum);
    } else if (sortOrder === 'sugar-low') {
        list.sort((a, b) => a.sugarNum - b.sugarNum);
    }

    return list;
}

function renderFavorites() {
    updateCategoryCounts();

    const grid = document.getElementById('favoritesGrid');
    if (!grid) return;

    const filtered = getFilteredFavorites();
    grid.innerHTML = '';

    if (favoriteBreads.length === 0) {
        grid.innerHTML = `<p style="color:#6f5a5d; grid-column: 1 / -1;">You don't have any saved favorites yet. Explore the Bread Collection to save your favorites!</p>`;
        return;
    }

    if (filtered.length === 0) {
        grid.innerHTML = `<p style="color:#6f5a5d; grid-column: 1 / -1;">No saved breads match your search or category filter.</p>`;
        return;
    }

    filtered.forEach(item => {
        const allergenChips = item.allergensList
            .map(a => `<span class="allergen_chip">${esc(a)}</span>`)
            .join('');

        const cardHtml = `
            <article class="fav_card">
                <div>
                    <div class="fav_card_top">
                        <button type="button" class="fav_heart_btn" onclick="removeFavorite('${esc(item.id)}')" aria-label="Remove ${esc(item.name)} from favorites" title="Remove from favorites">
                            ♥
                        </button>
                        <span class="saved_date">${esc(item.savedDate)}</span>
                    </div>

                    <div class="fav_cat_pill">
                        ${getCategoryIcon(item.category)}
                        <span>${esc(item.categoryLabel)}</span>
                    </div>

                    <h3>${esc(item.name)}</h3>
                    <p class="fav_desc">${esc(item.description)}</p>

                    <div class="nutri_box">
                        <div class="nutri_col">
                            <span class="nutri_label">ENERGY</span>
                            <span class="nutri_val">${esc(item.energy)}</span>
                            <span class="nutri_unit">${esc(item.energyUnit)}</span>
                        </div>
                        <div class="nutri_col ${item.sugarHighlight ? 'is-highlight' : ''}">
                            <span class="nutri_label">SUGAR</span>
                            <span class="nutri_val">${esc(item.sugar)}</span>
                            <span class="nutri_unit">${esc(item.sugarUnit)}</span>
                        </div>
                        <div class="nutri_col">
                            <span class="nutri_label">FIBER</span>
                            <span class="nutri_val">${esc(item.fiber)}</span>
                            <span class="nutri_unit"></span>
                        </div>
                        <div class="nutri_col">
                            <span class="nutri_label">PROTEIN</span>
                            <span class="nutri_val">${esc(item.protein)}</span>
                            <span class="nutri_unit"></span>
                        </div>
                    </div>

                    <p class="allergen_label">ALLERGEN INFORMATION:</p>
                    <div class="allergen_tags">${allergenChips}</div>

                    <div class="match_note">
                        <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 13 15" fill="none">
                            <path d="M5.06667 14L3.8 11.8667L1.4 11.3333L1.63333 8.86667L0 7L1.63333 5.13333L1.4 2.66667L3.8 2.13333L5.06667 0L7.33333 0.966667L9.6 0L10.8667 2.13333L13.2667 2.66667L13.0333 5.13333L14.6667 7L13.0333 8.86667L13.2667 11.3333L10.8667 11.8667L9.6 14L7.33333 13.0333L5.06667 14V14M6.63333 9.36667L10.4 5.6L9.46667 4.63333L6.63333 7.46667L5.2 6.06667L4.26667 7L6.63333 9.36667V9.36667" fill="#7B5900"/>
                        </svg>
                        <span>${esc(item.matchNote)}</span>
                    </div>
                </div>

                <div class="fav_card_footer">
                    <button type="button" class="btn_view_details" onclick="openBreadModal('${esc(item.id)}')">
                        VIEW DETAILS
                    </button>
                </div>
            </article>
        `;
        grid.insertAdjacentHTML('beforeend', cardHtml);
    });
}

async function removeFavorite(id) {
    const key = String(id);
    const previousList = [...favoriteBreads];

    favoriteBreads = favoriteBreads.filter(item => item.id !== key);
    renderFavorites();

    try {
        await apiRequest('/api/user/favorites/toggle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ product_id: Number(key) || key })
        });
    } catch (err) {
        console.error('Failed to remove favorite:', err);
        favoriteBreads = previousList;
        renderFavorites();
    }
}

function openBreadModal(id) {
    const item = favoriteBreads.find(b => b.id === String(id));
    if (!item) return;

    currentModalBreadId = item.id;

    const mImg = document.getElementById('mImg');
    if (mImg) mImg.style.backgroundImage = `url(${JSON.stringify(item.image)})`;

    const mZh = document.getElementById('mZh');
    if (mZh) {
        mZh.textContent = item.chineseTag;
        mZh.hidden = !item.chineseTag;
    }

    document.getElementById('mCat').textContent = item.modalCategory;
    document.getElementById('mName').textContent = item.name;
    document.getElementById('mPrice').textContent = item.price;
    document.getElementById('mYield').textContent = item.yieldText;
    document.getElementById('mDesc').textContent = item.modalDescription;

    document.getElementById('mKcal').textContent = `${item.energy} ${item.energyUnit}`.trim();
    document.getElementById('mKcalNote').textContent = item.kcalNote;
    document.getElementById('mSugar').textContent = item.sugar;
    document.getElementById('mSugarNote').textContent = item.sugarNote;
    document.getElementById('mServing').textContent = item.serving;
    document.getElementById('mServingNote').textContent = item.servingNote;

    const mWhy = document.getElementById('mWhy');
    if (mWhy) {
        mWhy.innerHTML = (item.whyMatches || []).map(reason => `<li>${esc(reason)}</li>`).join('');
    }

    document.getElementById('mIng').textContent = item.ingredients;
    document.getElementById('mAll').textContent = item.allergenDetails;

    const favBtn = document.getElementById('favBtn');
    if (favBtn) favBtn.setAttribute('aria-pressed', 'true');
    const favIcon = document.getElementById('favIcon');
    if (favIcon) favIcon.innerHTML = '♥';
    const favText = document.getElementById('favText');
    if (favText) favText.textContent = 'SAVED IN FAVORITES';

    const modal = document.getElementById('modal');
    if (modal) {
        syncModalOffset();
        modal.hidden = false;
        modal.classList.add('active');
    }
    document.body.classList.add('is-locked');
}

function closeBreadModal() {
    const modal = document.getElementById('modal');
    if (modal) {
        modal.classList.remove('active');
        modal.hidden = true;
    }
    document.body.classList.remove('is-locked');
    currentModalBreadId = null;
}

function setupEventListeners() {
    const modal = document.getElementById('modal');

    syncModalOffset();
    window.addEventListener('scroll', syncModalOffset, { passive: true });
    window.addEventListener('resize', () => {
        if (modal && !modal.hidden) syncModalOffset();
    });

    document.querySelectorAll('.cat_pill').forEach(pill => {
        pill.addEventListener('click', () => {
            document.querySelectorAll('.cat_pill').forEach(p => p.classList.remove('is-active'));
            pill.classList.add('is-active');
            activeCategory = pill.getAttribute('data-cat');
            renderFavorites();
        });
    });

    const searchInput = document.getElementById('searchInput');
    if (searchInput) {
        searchInput.addEventListener('input', e => {
            searchQuery = e.target.value.trim().toLowerCase();
            renderFavorites();
        });
    }

    const sortSelect = document.getElementById('sortSelect');
    if (sortSelect) {
        sortSelect.addEventListener('change', e => {
            sortOrder = e.target.value;
            renderFavorites();
        });
    }

    document.querySelectorAll('[data-close]').forEach(btn => {
        btn.addEventListener('click', closeBreadModal);
    });

    if (modal) {
        modal.addEventListener('click', e => {
            if (e.target === modal) closeBreadModal();
        });
    }

    document.addEventListener('keydown', e => {
        if (e.key === 'Escape' && modal && !modal.hidden) {
            closeBreadModal();
        }
    });

    const favBtn = document.getElementById('favBtn');
    if (favBtn) {
        favBtn.addEventListener('click', () => {
            if (!currentModalBreadId) return;
            removeFavorite(currentModalBreadId);
            closeBreadModal();
        });
    }
}