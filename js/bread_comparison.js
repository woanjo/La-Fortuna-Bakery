const API = window.LaFortunaAPI.base;

const STANDARD_CATEGORIES = [
    'Breads & Loaves',
    'Hopia & Dice Hopia',
    'Cookies & Biscuits',
    'Pastries & Tarts',
    'Glutinous / Rice Cakes',
    'Steamed Buns & Savories'
];

let productsData = [];
let selectedForCompare = [];
let favorites = [];
let isComparisonOpen = false;
let activeCategory = 'all';
let searchQuery = '';
let sortOrder = 'az';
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

function resolveImage(p) {
    const raw = p.image || (p.imageName ? '../img/' + encodeURIComponent(p.imageName) : '');
    if (!raw) return FALLBACK_IMG;
    try {
        const u = new URL(raw, document.baseURI);
        if (['http:', 'https:'].includes(u.protocol)) return u.href;
    } catch {}
    return FALLBACK_IMG;
}

function mapProduct(p) {
    const rawCat = String(p.cat || 'Uncategorized').trim();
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

    const allergenBadges = allergensArr.length
        ? allergensArr.map(a => ({
              type: 'warn',
              icon: 'fa-triangle-exclamation',
              text: a
          }))
        : [{ type: 'safe', icon: 'fa-check', text: 'No listed allergens' }];

    const allergensText =
        (allergensArr.length ? allergensArr.join(', ') : 'None recorded') +
        '. Cross-contact: ' +
        (p.cross || 'Not recorded');

    return {
        id: String(p.id),
        name: p.name || 'Unnamed Product',
        category: rawCat,
        categoryTag: rawCat,
        categoryLabel: rawCat.toUpperCase(),
        chineseTag: p.chinese_name || p.chineseName || p.zh || '',
        image: resolveImage(p),
        price: p.price != null ? `₱${Number(p.price).toFixed(2)}` : 'Price not recorded',
        shortUnit: p.serving ? `/ ${p.serving}` : '',
        description: p.desc || 'No description recorded.',
        ingredients: ingredientsArr.length ? ingredientsArr.join(', ') : 'None recorded',
        allergens: allergensText,
        allergenBadges,
        allergenSummary: `Cross-contact: ${p.cross || 'Not recorded'}`,
        calories: kcalVal != null ? `${kcalVal} kcal` : 'N/A',
        caloriesNum: kcalVal != null ? kcalVal : Number.MAX_SAFE_INTEGER,
        caloriesSub: p.serving ? `Per ${p.serving}` : 'Recorded value',
        sugar: sugarVal != null ? `${sugarVal}g` : 'N/A',
        sugarNum: sugarVal != null ? sugarVal : Number.MAX_SAFE_INTEGER,
        sugarSub: 'Recorded value',
        lowSugar: sugarVal != null && sugarVal <= 5,
        serving: p.serving || 'Not recorded',
        servingSub: 'Recorded serving',
        matchReasons: [
            'Verification status: ' +
                (p.verify || 'Unknown') +
                (p.flag ? ' — recipe update flagged' : '')
        ]
    };
}

function getAvailableCategories() {
    const seen = new Set();
    const list = [];
    for (const raw of [...STANDARD_CATEGORIES, ...productsData.map(p => p.category)]) {
        const clean = String(raw || '').trim();
        const key = clean.toLowerCase();
        if (clean && key !== 'uncategorized' && !seen.has(key)) {
            seen.add(key);
            list.push(clean);
        }
    }
    return list;
}

function renderCategoryPills() {
    const container = document.querySelector('.category-pills');
    if (!container) return;

    const categories = getAvailableCategories();
    const buttons = [
        `<button type="button" class="pill ${activeCategory === 'all' ? 'active' : ''}" data-cat="all">All Products</button>`,
        ...categories.map(cat => {
            const isActive = activeCategory.toLowerCase() === cat.toLowerCase();
            return `<button type="button" class="pill ${isActive ? 'active' : ''}" data-cat="${esc(cat)}">${esc(cat)}</button>`;
        })
    ];

    container.innerHTML = buttons.join('');

    container.querySelectorAll('.pill').forEach(btn => {
        btn.addEventListener('click', () => {
            container.querySelectorAll('.pill').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            activeCategory = btn.getAttribute('data-cat') || 'all';
            renderCollection();
        });
    });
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
    renderCategoryPills();
    setupEventListeners();
    updateSelectionUI();

    const gridContainer = document.getElementById('productsGrid');
    const showingCount = document.getElementById('showingCount');
    if (gridContainer) {
        gridContainer.innerHTML = `<p style="color: var(--color-text-muted); grid-column: 1 / -1;">Loading products...</p>`;
    }

    try {
        const [prodResult, dashData] = await Promise.all([
            apiRequest('/api/products'),
            apiRequest('/api/user/dashboard').catch(() => null)
        ]);

        if (dashData?.user) {
            const u = dashData.user;
            const userNameEl = document.getElementById('userName');
            const avatarEl = document.getElementById('avatar');
            const navAvatarImg = document.getElementById('navAvatarImg');

            const fullName = `${u.first_name || ''} ${u.last_name || ''}`.trim();
            const initials = `${(u.first_name?.[0] || '').toUpperCase()}${(u.last_name?.[0] || '').toUpperCase()}` || '--';

            if (userNameEl) {
                userNameEl.textContent = fullName || 'Member Profile';
            }
            if (avatarEl) {
                avatarEl.textContent = initials;
            }
            if (u.profile_image_url && navAvatarImg) {
                navAvatarImg.src = u.profile_image_url;
                navAvatarImg.hidden = false;
                if (avatarEl) avatarEl.hidden = true;
            } else if (navAvatarImg) {
                navAvatarImg.hidden = true;
                if (avatarEl) avatarEl.hidden = false;
            }

            if (Array.isArray(dashData.favorite_ids)) {
                favorites = dashData.favorite_ids.map(String);
            }
        }

        productsData = (prodResult.products || []).map(mapProduct);
        renderCategoryPills();
        renderCollection();
        updateSelectionUI();
    } catch (err) {
        console.error(err);
        if (showingCount) showingCount.textContent = 'Unable to load products';
        if (gridContainer) {
            gridContainer.innerHTML = `<p style="color: #b3161c; grid-column: 1 / -1;">Unable to load products. Make sure Flask is running and refresh.</p>`;
        }
    }
});

function getFilteredAndSortedProducts() {
    const list = productsData.filter(item => {
        const matchesCat =
            activeCategory === 'all' ||
            item.category.toLowerCase() === activeCategory.toLowerCase();
        const matchesQuery =
            !searchQuery ||
            item.name.toLowerCase().includes(searchQuery) ||
            item.description.toLowerCase().includes(searchQuery) ||
            item.ingredients.toLowerCase().includes(searchQuery);
        return matchesCat && matchesQuery;
    });

    if (sortOrder === 'az') {
        list.sort((a, b) => a.name.localeCompare(b.name));
    } else if (sortOrder === 'za') {
        list.sort((a, b) => b.name.localeCompare(a.name));
    } else if (sortOrder === 'cal-low') {
        list.sort((a, b) => a.caloriesNum - b.caloriesNum);
    } else if (sortOrder === 'sugar-low') {
        list.sort((a, b) => a.sugarNum - b.sugarNum);
    }

    return list;
}

function renderCollection() {
    const gridContainer = document.getElementById('productsGrid');
    if (!gridContainer) return;

    const showingCount = document.getElementById('showingCount');
    const filtered = getFilteredAndSortedProducts();

    if (showingCount) {
        showingCount.textContent = `Showing ${filtered.length} product${filtered.length === 1 ? '' : 's'}`;
    }
    gridContainer.innerHTML = '';

    if (filtered.length === 0) {
        gridContainer.innerHTML = `<p style="color: var(--color-text-muted); grid-column: 1 / -1;">No matching products found.</p>`;
        return;
    }

    filtered.forEach(item => {
        const isSelected = selectedForCompare.includes(item.id);
        const isFav = favorites.includes(item.id);

        const cardHtml = `
            <div class="product-card">
                <div class="card-image-wrap">
                    <img src="${esc(item.image)}" alt="${esc(item.name)}" onerror="this.onerror=null;this.src='${FALLBACK_IMG}'">
                    <span class="category-badge">${esc(item.categoryTag)}</span>
                    <button class="fav-btn-icon ${isFav ? 'favorited' : ''}" onclick="toggleFavorite('${esc(item.id)}')" aria-label="Toggle favorite">
                        <i class="${isFav ? 'fa-solid' : 'fa-regular'} fa-heart"></i>
                    </button>
                </div>
                <div class="card-content">
                    <h3 class="card-title">${esc(item.name)}</h3>
                    <p class="card-desc">${esc(item.description)}</p>
                    <div class="card-stats">
                        <span class="stat-chip"><i class="fa-solid fa-fire"></i> ${esc(item.calories)}</span>
                        <span class="stat-chip"><i class="fa-solid fa-cube"></i> ${esc(item.sugar)} sugar</span>
                    </div>
                    <div class="card-actions">
                        <button class="btn-view-details" onclick="openProductModal('${esc(item.id)}')">
                            <i class="fa-regular fa-eye"></i> VIEW DETAILS
                        </button>
                        <button class="btn-compare-check ${isSelected ? 'active' : ''}" onclick="toggleCompare('${esc(item.id)}')">
                            <span class="compare-checkbox" aria-hidden="true">${isSelected ? '<i class="fa-solid fa-check"></i>' : ''}</span> Compare
                        </button>
                    </div>
                </div>
            </div>
        `;
        gridContainer.insertAdjacentHTML('beforeend', cardHtml);
    });
}

function toggleCompare(id) {
    const key = String(id);
    const index = selectedForCompare.indexOf(key);
    if (index > -1) {
        selectedForCompare.splice(index, 1);
    } else {
        if (selectedForCompare.length >= 4) {
            alert('Maximum 4 products allowed for comparison.');
            return;
        }
        selectedForCompare.push(key);
    }

    if (isComparisonOpen && selectedForCompare.length < 2) {
        closeComparisonView();
    } else if (isComparisonOpen) {
        renderComparisonTable();
    }

    updateSelectionUI();
    renderCollection();
}

async function toggleFavorite(id) {
    const key = String(id);
    const index = favorites.indexOf(key);
    const wasFavorited = index > -1;

    if (wasFavorited) {
        favorites.splice(index, 1);
    } else {
        favorites.push(key);
    }
    renderCollection();
    if (isComparisonOpen) renderComparisonTable();
    syncModalFavButton(key);

    try {
        const data = await apiRequest('/api/user/favorites/toggle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ product_id: Number(key) || key })
        });

        if (typeof data.favorited === 'boolean') {
            const currentIdx = favorites.indexOf(key);
            if (data.favorited && currentIdx === -1) favorites.push(key);
            if (!data.favorited && currentIdx > -1) favorites.splice(currentIdx, 1);
        }
    } catch (err) {
        console.error('Failed to update favorite:', err);
        const rollbackIdx = favorites.indexOf(key);
        if (wasFavorited && rollbackIdx === -1) favorites.push(key);
        if (!wasFavorited && rollbackIdx > -1) favorites.splice(rollbackIdx, 1);
    }

    renderCollection();
    if (isComparisonOpen) renderComparisonTable();
    syncModalFavButton(key);
}

function openComparisonView() {
    if (selectedForCompare.length < 2) {
        alert('Please select at least 2 products to compare.');
        return;
    }
    isComparisonOpen = true;

    const collectionView = document.getElementById('collectionView');
    const comparisonSection = document.getElementById('comparisonSection');

    if (collectionView) collectionView.style.display = 'none';
    if (comparisonSection) comparisonSection.style.display = 'block';

    renderComparisonTable();
    window.scrollTo({ top: 0, behavior: 'smooth' });
}

function closeComparisonView() {
    isComparisonOpen = false;

    const collectionView = document.getElementById('collectionView');
    const comparisonSection = document.getElementById('comparisonSection');

    if (comparisonSection) comparisonSection.style.display = 'none';
    if (collectionView) collectionView.style.display = 'block';

    updateSelectionUI();
}

function renderComparisonTable() {
    const table = document.getElementById('comparisonTable');
    if (!table) return;

    const comparedItems = selectedForCompare
        .map(id => productsData.find(p => p.id === id))
        .filter(Boolean);

    const hasEmptySlot = comparedItems.length < 4;

    const headerCols =
        comparedItems
            .map(
                item => `
        <th class="col-product">
            <div class="prod-header-card">
                <span class="tag">${esc(item.categoryLabel)}</span>
                <div class="thumb-container">
                    <img src="${esc(item.image)}" alt="${esc(item.name)}" onerror="this.onerror=null;this.src='${FALLBACK_IMG}'">
                </div>
                <h4>${esc(item.name)}</h4>
                <div class="price">${esc(item.price)} <span class="unit">${esc(item.shortUnit)}</span></div>
                <button class="btn-remove" onclick="toggleCompare('${esc(item.id)}')">✕ REMOVE</button>
            </div>
        </th>
    `
            )
            .join('') +
        (hasEmptySlot
            ? `
        <th class="col-product empty-slot">
            <div class="add-slot-card">
                <div class="plus-icon">+</div>
                <h4>Add Another Product</h4>
                <p>Select up to 4 products to compare.</p>
                <button class="btn-add-product" onclick="closeComparisonView()">ADD PRODUCT</button>
            </div>
        </th>
    `
            : '');

    const totalCols = 1 + comparedItems.length + (hasEmptySlot ? 1 : 0);

    const descCells =
        comparedItems.map(item => `<td>${esc(item.description)}</td>`).join('') +
        (hasEmptySlot ? `<td class="empty-cell">—</td>` : '');

    const ingCells =
        comparedItems.map(item => `<td class="ingredients-text">${esc(item.ingredients)}</td>`).join('') +
        (hasEmptySlot ? `<td class="empty-cell">—</td>` : '');

    const allergenCells =
        comparedItems
            .map(item => {
                const badgesHtml = item.allergenBadges
                    .map(
                        b => `
            <span class="allergen-tag ${esc(b.type)}">
                ${b.icon ? `<i class="fa-solid ${esc(b.icon)}"></i> ` : ''}${esc(b.text)}
            </span>
        `
                    )
                    .join('');
                return `
            <td>
                <div class="tags-group">${badgesHtml}</div>
                <div class="allergen-subtext">${esc(item.allergenSummary)}</div>
            </td>
        `;
            })
            .join('') + (hasEmptySlot ? `<td class="empty-cell">—</td>` : '');

    const calCells =
        comparedItems
            .map(
                item => `
        <td>
            <div class="stat-value">${esc(item.calories)}</div>
            <div class="stat-sub">${esc(item.caloriesSub)}</div>
        </td>
    `
            )
            .join('') + (hasEmptySlot ? `<td class="empty-cell">—</td>` : '');

    const sugarCells =
        comparedItems
            .map(
                item => `
        <td>
            <div class="stat-value">
                ${esc(item.sugar)}
                ${item.lowSugar ? `<span class="highlight-badge green">LOW SUGAR</span>` : ''}
            </div>
            <div class="stat-sub">${esc(item.sugarSub)}</div>
        </td>
    `
            )
            .join('') + (hasEmptySlot ? `<td class="empty-cell">—</td>` : '');

    const actionCells =
        comparedItems
            .map(item => {
                const isFav = favorites.includes(item.id);
                return `
            <td>
                <button class="btn-fav" onclick="toggleFavorite('${esc(item.id)}')">
                    <i class="${isFav ? 'fa-solid' : 'fa-regular'} fa-heart"></i> ${isFav ? 'SAVED IN FAVORITES' : 'ADD TO FAVORITES'}
                </button>
            </td>
        `;
            })
            .join('') + (hasEmptySlot ? `<td class="empty-cell">—</td>` : '');

    table.innerHTML = `
        <thead>
            <tr>
                <th class="col-label">
                    <span class="group-tag">PRODUCT PROFILES</span>
                    <span class="group-sub">SHOWING ${comparedItems.length} OF 4 FORMULATIONS</span>
                </th>
                ${headerCols}
            </tr>
        </thead>
        <tbody>
            <tr class="section-row">
                <td colspan="${totalCols}">
                     <i class="fa-regular fa-folder-open"></i> PRODUCT INFORMATION</td>
            </tr>
            <tr>
                <td class="row-label">PRODUCT DESCRIPTION</td>
                ${descCells}
            </tr>
            <tr>
                <td class="row-label">INGREDIENTS</td>
                ${ingCells}
            </tr>
            <tr>
                <td class="row-label">ALLERGENS</td>
                ${allergenCells}
            </tr>
            <tr class="section-row">
                <td colspan="${totalCols}"><i class="fa-solid fa-droplet"></i> NUTRITION INFORMATION</td>
            </tr>
            <tr>
                <td class="row-label">CALORIES</td>
                ${calCells}
            </tr>
            <tr>
                <td class="row-label">SUGAR</td>
                ${sugarCells}
            </tr>
            <tr>
                <td class="row-label">ACTIONS</td>
                ${actionCells}
            </tr>
        </tbody>
    `;
}

function updateSelectionUI() {
    const count = selectedForCompare.length;

    const selectionBadgeText = document.getElementById('selectionBadgeText');
    if (selectionBadgeText) selectionBadgeText.textContent = `${count} selected for comparison`;

    const compStatusText = document.getElementById('compStatusText');
    if (compStatusText) compStatusText.textContent = `${count} OF 4 ITEMS SELECTED`;

    const addAnotherBreadBtn = document.getElementById('addAnotherBreadBtn');
    if (addAnotherBreadBtn) {
        addAnotherBreadBtn.innerHTML = `<i class="fa-solid fa-circle-plus"></i> ADD ANOTHER PRODUCT (${count}/4 SELECTED)`;
    }

    const bottomBarTitle = document.getElementById('bottomBarTitle');
    if (bottomBarTitle) {
        bottomBarTitle.innerHTML = `${count} ${count === 1 ? 'ITEM' : 'ITEMS'} SELECTED FOR COMPARISON <span class="bar-max">(Max 4)</span>`;
    }

    const chipsContainer = document.getElementById('selectedChips');
    if (chipsContainer) {
        chipsContainer.innerHTML = '';
        selectedForCompare.forEach(id => {
            const item = productsData.find(p => p.id === id);
            if (item) {
                const chip = document.createElement('div');
                chip.className = 'chip';
                chip.innerHTML = `
                    ${esc(item.name)}
                    <i class="fa-solid fa-xmark close-chip" onclick="toggleCompare('${esc(id)}')"></i>
                `;
                chipsContainer.appendChild(chip);
            }
        });
    }

    const bottomBar = document.getElementById('bottomBar');
    if (bottomBar) {
        bottomBar.style.display = count > 0 && !isComparisonOpen ? 'flex' : 'none';
    }
}

function openProductModal(id) {
    const item = productsData.find(b => b.id === String(id));
    if (!item) return;

    currentModalBreadId = item.id;

    const mImg = document.getElementById('mImg');
    if (mImg) mImg.style.backgroundImage = `url(${JSON.stringify(item.image)})`;

    const mZh = document.getElementById('mZh');
    if (mZh) {
        mZh.textContent = item.chineseTag;
        mZh.hidden = !item.chineseTag;
    }

    document.getElementById('mCat').textContent = item.categoryTag;
    document.getElementById('mName').textContent = item.name;
    document.getElementById('mPrice').textContent = item.price;
    document.getElementById('mYield').textContent = item.shortUnit;
    document.getElementById('mDesc').textContent = item.description;

    document.getElementById('mKcal').textContent = item.calories;
    document.getElementById('mKcalNote').textContent = item.caloriesSub;
    document.getElementById('mSugar').textContent = item.sugar;
    document.getElementById('mSugarNote').textContent = item.sugarSub;
    document.getElementById('mServing').textContent = item.serving;
    document.getElementById('mServingNote').textContent = item.servingSub;

    const mWhy = document.getElementById('mWhy');
    if (mWhy) {
        mWhy.innerHTML = (item.matchReasons || []).map(reason => `<li>${esc(reason)}</li>`).join('');
    }

    document.getElementById('mIng').textContent = item.ingredients;
    document.getElementById('mAll').textContent = item.allergens;

    const favBtn = document.getElementById('favBtn');
    if (favBtn) {
        favBtn.setAttribute('data-product-id', item.id);
        syncModalFavButton(item.id);
    }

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

function syncModalFavButton(id) {
    const modalFavBtn = document.getElementById('favBtn');
    if (!modalFavBtn || modalFavBtn.getAttribute('data-product-id') !== id) return;
    const isFav = favorites.includes(id);
    modalFavBtn.innerHTML = `<i class="${isFav ? 'fa-solid' : 'fa-regular'} fa-heart"></i> <span id="favText">${isFav ? 'SAVED IN FAVORITES' : 'ADD TO FAVORITES'}</span>`;
}

function clearAllSelections() {
    selectedForCompare = [];
    if (isComparisonOpen) {
        closeComparisonView();
    }
    updateSelectionUI();
    renderCollection();
}

function setupEventListeners() {
    const modal = document.getElementById('modal');

    syncModalOffset();
    window.addEventListener('scroll', syncModalOffset, { passive: true });
    window.addEventListener('resize', () => {
        if (modal && !modal.hidden) syncModalOffset();
    });

    document.querySelectorAll('[data-close]').forEach(element => {
        element.addEventListener('click', closeBreadModal);
    });

    if (modal) {
        modal.addEventListener('click', e => {
            if (e.target === modal) closeBreadModal();
        });
    }

    document.addEventListener('keydown', e => {
        if (e.key === 'Escape' && modal && !modal.hidden) closeBreadModal();
    });

    const modalFavBtn = document.getElementById('favBtn');
    if (modalFavBtn) {
        modalFavBtn.addEventListener('click', () => {
            const id = modalFavBtn.getAttribute('data-product-id');
            if (id) toggleFavorite(id);
        });
    }

    const compareSelectedBtn = document.getElementById('compareSelectedBtn');
    if (compareSelectedBtn) compareSelectedBtn.addEventListener('click', openComparisonView);

    const backToCollectionBtn = document.getElementById('backToCollectionBtn');
    if (backToCollectionBtn) backToCollectionBtn.addEventListener('click', closeComparisonView);

    const addAnotherBreadBtn = document.getElementById('addAnotherBreadBtn');
    if (addAnotherBreadBtn) addAnotherBreadBtn.addEventListener('click', closeComparisonView);

    const resetAllBtn = document.getElementById('resetAllBtn');
    if (resetAllBtn) resetAllBtn.addEventListener('click', clearAllSelections);

    const clearAllBtn = document.getElementById('clearAllBtn');
    if (clearAllBtn) clearAllBtn.addEventListener('click', clearAllSelections);

    const searchInput = document.getElementById('searchInput');
    if (searchInput) {
        searchInput.addEventListener('input', e => {
            searchQuery = e.target.value.trim().toLowerCase();
            renderCollection();
        });
    }

    const sortSelect = document.getElementById('sortSelect');
    if (sortSelect) {
        sortSelect.addEventListener('change', e => {
            sortOrder = e.target.value;
            renderCollection();
        });
    }
}