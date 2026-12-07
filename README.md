# La Fortuna Bakeshop — Web Application

A full-stack bakery catalog, nutrition comparison, and AI-assisted dietary recommendation web application built for **La Fortuna Bakeshop** (Traditional Chinese-Filipino Bakery • Cebu City • Est. 1953).

---

## Overview

The La Fortuna Bakeshop web platform helps customers explore traditional Chinese-Filipino breads, hopia, pastries, rice cakes, and steamed savories while filtering products around their personal allergens, avoided ingredients, and nutrition goals.

### Key Features

* **Member Onboarding & Profile Settings (`onboarding.html`, `profile_settings.html`)**
  * Account management, profile portrait upload, and password updates.
  * Saved dietary preferences including allergens to avoid, avoided ingredients, preferred bread categories, and nutrition goals (`Low Calorie`, `Low Sugar`, `High Protein`, `High Fiber`, `Low Fat`, `Low Sodium`).
* **Personalized Dashboard (`dashboard.html`)**
  * Displays an overview of active dietary preferences, saved favorites count, and tailored product matches.
  * Quick-view product details modal with ingredients, allergen verification notes, and cross-contact disclaimers.
* **Bread Collection & Side-by-Side Comparison (`bread_comparison.html`)**
  * Real-time search, category filtering (`Breads & Loaves`, `Hopia & Dice Hopia`, `Cookies & Biscuits`, `Pastries & Tarts`, `Glutinous / Rice Cakes`, `Steamed Buns & Savories`), and sorting (A–Z, Z–A, Lowest Calories, Lowest Sugar).
  * Multi-product comparison tray allowing customers to compare up to **4 products** side-by-side across descriptions, ingredients, allergens, calories, and sugar content.
* **AI Recommendations & Assistant (`recommendations.html`, `ai_assistant.js`)**
  * Personalized bread recommendations scored against user dietary profiles.
  * Floating **Ask La Fortuna** conversational assistant available across pages to answer questions about products, ingredients, and allergens.
* **Favorites & Customer Feedback (`favorites.html`, `feedback.html`)**
  * Save/unsave favorite bakeshop items and submit customer feedback.

---

## Project Structure

```text
├── html/ (or root pages)
│   ├── login.html                # Member authentication
│   ├── onboarding.html           # First-time dietary preference setup
│   ├── dashboard.html            # Personalized overview & catalog highlights
│   ├── bread_comparison.html     # Full collection & up to 4-item comparison
│   ├── recommendations.html      # Tailored AI bread recommendations
│   ├── favorites.html            # Saved customer favorites
│   ├── feedback.html             # Customer feedback submission
│   └── profile_settings.html     # Account info, portrait, dietary & password settings
├── css/
│   ├── dashboard.css
│   ├── bread_comparison.css
│   ├── recommendations.css
│   ├── favorites.css
│   ├── feedback.css
│   ├── profile_settings.css
│   └── ai_assistant.css
├── js/
│   ├── api_config.js             # Backend API base URL configuration
│   ├── dashboard.js
│   ├── bread_comparison.js
│   ├── recommendations.js
│   ├── favorites.js
│   ├── feedback.js
│   ├── profile_settings.js
│   └── ai_assistant.js
├── img/
│   └── LaFortuna_logo.jpeg       # Brand logo & product imagery
└── backend/                      # Flask REST API & database
```

---

## Tech Stack

* **Frontend:** HTML5, CSS3 (Custom Properties, Grid, Flexbox), Vanilla JavaScript (ES6+)
* **Typography & Icons:** Playfair Display, Plus Jakarta Sans, Space Mono / JetBrains Mono, Font Awesome 6
* **Backend:** Python / Flask REST API (cookie-based session authentication)

---

## Getting Started

Image uploads use the existing PostgreSQL database. Apply Alembic revision `2ba0d16794ae` with `flask --app app db upgrade 2ba0d16794ae` from `backend` before enabling uploads on Railway. No volume or additional environment variables are required. Existing public URLs stay valid. Previously stored private provider references require re-upload. Rolling back to `8cd6e04de9b2` deletes database-backed images and clears their references. Back up the image table and references before a downgrade.

---
### Prerequisites

* Python 3.9+ with Flask installed
* A modern web browser (Chrome, Edge, Firefox, or Safari)

### 1. Start the Flask Backend

1. Navigate to your backend directory and activate your virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate        # On Windows: venv\Scripts\activate
   ```
2. Install dependencies and start the server:
   ```bash
   pip install -r requirements.txt
   python app.py
   ```
3. Verify the API base URL in `js/api_config.js` matches your running Flask server (e.g., `http://127.0.0.1:5000`).

### 2. Launch the Frontend

Serve the project folder with a local static server (such as VS Code **Live Server** or `python -m http.server 5500`) so session cookies (`credentials: 'include'`) work properly across pages, then open `login.html` or `dashboard.html` in your browser.

---

## API Endpoints Used by the Frontend

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/products` | Fetch all bakeshop products and nutrition/allergen metadata |
| `GET` | `/api/recommendations` | Fetch personalized product scores and match reasons |
| `GET` | `/api/user/dashboard` | Fetch logged-in user profile, preferences, and favorite IDs |
| `GET` / `PUT` | `/api/user/preferences` | Retrieve or update dietary preferences and allergens |
| `POST` | `/api/user/favorites/toggle` | Add or remove a product from user favorites |

---

## Heritage & Disclaimer

**La Fortuna Bakeshop Inc.** — Flagship Bakery located at Osmeña Blvd, Cebu City, Philippines (Est. 1953).
*Allergen & Nutrition Notice:* Product allergen and nutritional values are maintained from bakery records. Customers with severe allergies should confirm ingredients and potential cross-contact directly with the bakery prior to consumption.
