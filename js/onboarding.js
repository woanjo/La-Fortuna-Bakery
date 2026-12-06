document.addEventListener('DOMContentLoaded', async () => {
  const $ = id => document.getElementById(id);
  const API = window.LaFortunaAPI.base;
  const returnUrl = 'dashboard.html';

  const text = (id, value) => {
    const el = $(id);
    if (el) el.textContent = value ?? '';
  };

  const esc = value =>
    String(value ?? '').replace(/[&<>"']/g, c => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;'
    }[c]));

  let toastTimer = null;
  function showToast(message) {
    const toast = $('toast');
    if (!toast) return;
    toast.textContent = message;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toast.hidden = true;
    }, 3200);
  }

  async function request(path, opts = {}) {
    const r = await fetch(API + path, {
      credentials: 'include',
      cache: 'no-store',
      ...opts
    });
    if (r.status === 401) {
      location.replace('login.html');
      throw Error('Login required');
    }
    const payload = await r.json().catch(() => ({}));
    if (!r.ok) {
      throw Error(payload.message || `Request failed: ${r.status}`);
    }
    return payload;
  }

  const options = {
    allergens: [
      'Wheat / Gluten',
      'Dairy / Milk',
      'Eggs',
      'Peanuts',
      'Tree Nuts',
      'Sesame',
      'Soy'
    ],
    dietary_goals: [
      { id: 'low_calorie', label: 'Low Calorie', desc: 'Prioritize lighter breads with fewer calories' },
      { id: 'low_sugar', label: 'Low Sugar', desc: 'Minimize added and total sugars per portion' },
      { id: 'high_protein', label: 'High Protein', desc: 'Boost breads higher in protein content' },
      { id: 'high_fiber', label: 'High Fiber', desc: 'Favor whole-grain and fiber-rich options' },
      { id: 'low_fat', label: 'Low Fat', desc: 'Keep total fat content on the lower side' },
      { id: 'low_sodium', label: 'Low Sodium', desc: 'Limit sodium levels per serving' }
    ],
    categories: [
      'Breads & Loaves',
      'Hopia & Dice Hopia',
      'Cookies & Biscuits',
      'Pastries & Tarts',
      'Glutinous / Rice Cakes',
      'Steamed Buns & Savories'
    ],
    ingredients: [
      'Lard / Pork Fat',
      'Refined White Sugar',
      'Margarine / Shortening',
      'Grated Coconut / Copra',
      'Processed / Cheddar Cheese',
      'Raisins',
      'Artificial Food Coloring'
    ]
  };

  const state = {
    allergens: new Set(),
    noAllergens: false,
    dietary_goals: new Set(),
    bread_preferences: new Set(),
    avoided_ingredients: [],
    otherOpen: {
      allergen: false,
      goal: false,
      category: false
    }
  };

  let currentStep = 1;
  let currentUser = null;

  function setStep(step) {
    currentStep = step;
    text('stepEyebrow', `WELCOME SETUP • STEP ${step} OF 3`);

    document.querySelectorAll('[data-step-bar]').forEach(bar => {
      bar.classList.toggle('is-active', Number(bar.dataset.stepBar) <= step);
    });

    document.querySelectorAll('[data-step-panel]').forEach(panel => {
      panel.hidden = Number(panel.dataset.stepPanel) !== step;
    });

    $('prevBtn').disabled = step === 1;
    $('nextBtn').hidden = step === 3;
    $('saveBtn').hidden = step !== 3;
  }

  function renderAvoidedTags() {
    const box = $('avoidedTags');
    box.replaceChildren();
    if (!state.avoided_ingredients.length) {
      const span = document.createElement('span');
      span.className = 'tag tag-grey';
      span.textContent = 'No avoided ingredients added';
      box.append(span);
      return;
    }

    state.avoided_ingredients.forEach((ing, index) => {
      const tag = document.createElement('span');
      tag.className = 'tag tag-maroon';
      tag.textContent = ing + ' ';

      const rmBtn = document.createElement('button');
      rmBtn.type = 'button';
      rmBtn.dataset.rmIng = String(index);
      rmBtn.setAttribute('aria-label', `Remove ${ing}`);
      rmBtn.innerHTML = '&times;';

      tag.append(rmBtn);
      box.append(tag);
    });
  }

  function renderAllChoices() {
    // 1. Allergens + "+ Others"
    const allAllergens = [...new Set([...options.allergens, ...state.allergens])];
    $('allergenOptions').innerHTML =
      allAllergens
        .map(item => {
          const selected = state.allergens.has(item);
          return `<button type="button" class="choice_chip choice_chip--allergen ${selected ? 'is-selected' : ''}" data-allergen="${esc(item)}">${selected ? '&#10003; ' : ''}${esc(item)}</button>`;
        })
        .join('') +
      `<button type="button" class="choice_chip choice_chip--other ${state.otherOpen.allergen ? 'is-open' : ''}" id="toggleOtherAllergen">+ Others</button>`;

    $('otherAllergenBox').hidden = !state.otherOpen.allergen;

    const noAllergensBtn = $('noAllergensBtn');
    noAllergensBtn.classList.toggle('is-selected', state.noAllergens);
    noAllergensBtn.innerHTML = state.noAllergens
      ? '&#10003; I have no known food allergies'
      : 'I have no known food allergies';

    // 2. Nutrition Goals + "+ Others"
    const knownGoalIds = new Set(options.dietary_goals.map(g => g.id));
    const customGoals = [...state.dietary_goals]
      .filter(id => !knownGoalIds.has(id))
      .map(id => ({ id, label: id, desc: 'Custom nutrition preference' }));

    $('goalOptions').innerHTML =
      [...options.dietary_goals, ...customGoals]
        .map(goal => {
          const selected = state.dietary_goals.has(goal.id);
          return `<button type="button" class="goal_card ${selected ? 'is-selected' : ''}" data-goal="${esc(goal.id)}"><strong>${selected ? '&#10003; ' : ''}${esc(goal.label)}</strong><span>${esc(goal.desc)}</span></button>`;
        })
        .join('') +
      `<button type="button" class="goal_card goal_card--other ${state.otherOpen.goal ? 'is-open' : ''}" id="toggleOtherGoal"><strong>+ Others</strong><span>Add a custom nutrition goal</span></button>`;

    $('otherGoalBox').hidden = !state.otherOpen.goal;

    // 3. Bread & Bakeshop Categories + "+ Others"
    const allCategories = [...new Set([...options.categories, ...state.bread_preferences])];
    $('categoryOptions').innerHTML =
      allCategories
        .map(cat => {
          const selected = state.bread_preferences.has(cat);
          return `<button type="button" class="choice_chip ${selected ? 'is-selected' : ''}" data-cat="${esc(cat)}">${selected ? '&#10003; ' : ''}${esc(cat)}</button>`;
        })
        .join('') +
      `<button type="button" class="choice_chip choice_chip--other ${state.otherOpen.category ? 'is-open' : ''}" id="toggleOtherCategory">+ Others</button>`;

    $('otherCategoryBox').hidden = !state.otherOpen.category;

    $('masterIngredientList').innerHTML = options.ingredients
      .map(ing => `<option value="${esc(ing)}"></option>`)
      .join('');

    renderAvoidedTags();
  }

  // Allergen events
  $('allergenOptions').addEventListener('click', e => {
    if (e.target.closest('#toggleOtherAllergen')) {
      state.otherOpen.allergen = !state.otherOpen.allergen;
      if (state.otherOpen.allergen) state.noAllergens = false;
      renderAllChoices();
      if (state.otherOpen.allergen) $('otherAllergenInput').focus();
      return;
    }
    const btn = e.target.closest('[data-allergen]');
    if (!btn) return;
    const val = btn.dataset.allergen;
    state.allergens.has(val) ? state.allergens.delete(val) : state.allergens.add(val);
    if (state.allergens.size > 0) state.noAllergens = false;
    renderAllChoices();
  });

  function addCustomAllergen() {
    const input = $('otherAllergenInput');
    const val = input.value.trim();
    if (!val) return;
    if (!options.allergens.includes(val)) options.allergens.push(val);
    state.allergens.add(val);
    state.noAllergens = false;
    input.value = '';
    renderAllChoices();
  }

  $('addOtherAllergenBtn').addEventListener('click', addCustomAllergen);
  $('otherAllergenInput').addEventListener('keydown', e => {
    if (e.key === 'Enter') {
      e.preventDefault();
      addCustomAllergen();
    }
  });

  $('noAllergensBtn').addEventListener('click', () => {
    state.noAllergens = !state.noAllergens;
    if (state.noAllergens) {
      state.allergens.clear();
      state.otherOpen.allergen = false;
    }
    renderAllChoices();
  });

  // Goal events
  $('goalOptions').addEventListener('click', e => {
    if (e.target.closest('#toggleOtherGoal')) {
      state.otherOpen.goal = !state.otherOpen.goal;
      renderAllChoices();
      if (state.otherOpen.goal) $('otherGoalInput').focus();
      return;
    }
    const btn = e.target.closest('[data-goal]');
    if (!btn) return;
    const val = btn.dataset.goal;
    state.dietary_goals.has(val) ? state.dietary_goals.delete(val) : state.dietary_goals.add(val);
    renderAllChoices();
  });

  function addCustomGoal() {
    const input = $('otherGoalInput');
    const val = input.value.trim();
    if (!val) return;
    state.dietary_goals.add(val);
    input.value = '';
    renderAllChoices();
  }

  $('addOtherGoalBtn').addEventListener('click', addCustomGoal);
  $('otherGoalInput').addEventListener('keydown', e => {
    if (e.key === 'Enter') {
      e.preventDefault();
      addCustomGoal();
    }
  });

  // Category events
  $('categoryOptions').addEventListener('click', e => {
    if (e.target.closest('#toggleOtherCategory')) {
      state.otherOpen.category = !state.otherOpen.category;
      renderAllChoices();
      if (state.otherOpen.category) $('otherCategoryInput').focus();
      return;
    }
    const btn = e.target.closest('[data-cat]');
    if (!btn) return;
    const val = btn.dataset.cat;
    state.bread_preferences.has(val) ? state.bread_preferences.delete(val) : state.bread_preferences.add(val);
    renderAllChoices();
  });

  function addCustomCategory() {
    const input = $('otherCategoryInput');
    const val = input.value.trim();
    if (!val) return;
    if (!options.categories.includes(val)) options.categories.push(val);
    state.bread_preferences.add(val);
    input.value = '';
    renderAllChoices();
  }

  $('addOtherCategoryBtn').addEventListener('click', addCustomCategory);
  $('otherCategoryInput').addEventListener('keydown', e => {
    if (e.key === 'Enter') {
      e.preventDefault();
      addCustomCategory();
    }
  });

  // Avoided ingredients events
  function addAvoidedIngredient() {
    const input = $('avoidedIngInput');
    const raw = input.value.trim();
    if (!raw) return;
    const canonical = options.ingredients.find(i => i.toLowerCase() === raw.toLowerCase()) || raw;
    if (!state.avoided_ingredients.some(i => i.toLowerCase() === canonical.toLowerCase())) {
      state.avoided_ingredients.push(canonical);
    }
    input.value = '';
    renderAvoidedTags();
  }

  $('addAvoidedIngBtn').addEventListener('click', addAvoidedIngredient);
  $('avoidedIngInput').addEventListener('keydown', e => {
    if (e.key === 'Enter') {
      e.preventDefault();
      addAvoidedIngredient();
    }
  });

  $('avoidedTags').addEventListener('click', e => {
    const btn = e.target.closest('[data-rm-ing]');
    if (!btn) return;
    state.avoided_ingredients.splice(Number(btn.dataset.rmIng), 1);
    renderAvoidedTags();
  });

  // Stepper navigation
  $('nextBtn').addEventListener('click', () => {
    if (currentStep < 3) setStep(currentStep + 1);
  });

  $('prevBtn').addEventListener('click', () => {
    if (currentStep > 1) setStep(currentStep - 1);
  });

  async function completeOnboarding(payload) {
    const saveBtn = $('saveBtn');
    const skipBtn = $('skipBtn');
    saveBtn.disabled = true;
    skipBtn.disabled = true;

    try {
      await request('/api/user/preferences', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      if (currentUser?.id) {
        localStorage.setItem(`lf_onboarded_${currentUser.id}`, 'true');
      }
      location.replace(returnUrl);
    } catch (err) {
      showToast(err.message);
      saveBtn.disabled = false;
      skipBtn.disabled = false;
    }
  }

  $('saveBtn').addEventListener('click', () => {
    completeOnboarding({
      allergens: [...state.allergens],
      dietary_goals: [...state.dietary_goals],
      bread_preferences: [...state.bread_preferences],
      avoided_ingredients: [...state.avoided_ingredients],
      onboarding_completed: true
    });
  });

  $('skipBtn').addEventListener('click', () => {
    completeOnboarding({
      allergens: [],
      dietary_goals: [],
      bread_preferences: [],
      avoided_ingredients: [],
      onboarding_completed: true
    });
  });

  renderAllChoices();
  setStep(1);

  try {
    const [dashData, prefMeta, prodResult] = await Promise.all([
      request('/api/user/dashboard'),
      request('/api/user/preferences').catch(() => null),
      request('/api/products').catch(() => ({ products: [] }))
    ]);

    currentUser = dashData.user;
    text('firstName', currentUser.first_name);
    text('userName', `${currentUser.first_name} ${currentUser.last_name}`);
    text('avatar', `${currentUser.first_name?.[0] || ''}${currentUser.last_name?.[0] || ''}`);

    const mergeUniqueLabels = (baseList, incomingList) => {
      const seen = new Set(baseList.map(item => item.toLowerCase()));
      const merged = [...baseList];
      (incomingList || []).forEach(raw => {
        const clean = String(raw || '').trim();
        if (clean && !seen.has(clean.toLowerCase())) {
          seen.add(clean.toLowerCase());
          merged.push(clean);
        }
      });
      return merged;
    };

    if (prefMeta?.options) {
      options.allergens = mergeUniqueLabels(options.allergens, prefMeta.options.allergens);
      if (prefMeta.options.dietary_goals?.length) {
        options.dietary_goals = prefMeta.options.dietary_goals;
      }
      options.categories = mergeUniqueLabels(options.categories, prefMeta.options.categories);
      options.ingredients = mergeUniqueLabels(options.ingredients, prefMeta.options.ingredients);
    } else if (prodResult.products?.length) {
      const cats = prodResult.products.map(b => b.cat).filter(Boolean);
      const ings = prodResult.products.flatMap(b => b.ingredients || []).filter(Boolean);
      options.categories = mergeUniqueLabels(options.categories, cats);
      options.ingredients = mergeUniqueLabels(options.ingredients, ings);
    }

    const saved = prefMeta?.preferences || dashData?.preferences || {};
    (saved.allergens || []).forEach(a => state.allergens.add(a));
    (saved.dietary_goals || []).forEach(g => state.dietary_goals.add(g));
    (saved.bread_preferences || []).forEach(c => state.bread_preferences.add(c));
    state.avoided_ingredients = [...new Set(saved.avoided_ingredients || [])];

    renderAllChoices();
  } catch (err) {
    console.error(err);
  }
});