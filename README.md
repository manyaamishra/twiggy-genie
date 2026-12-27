# Twiggy Genie

**Live demo:** https://twiggy-genie-1i4s.onrender.com (the first visit can take about a minute while it wakes up)

Order food by chatting. Genie finds dishes, fills your cart and plans group meals, in English, Hindi or Hinglish. The code, not the AI, enforces your diet and allergies.

| Home | Chat |
| --- | --- |
| ![Home page with dish cards](docs/home.png) | ![Genie planning a group dinner, with the Checked for box](docs/chat.png) |

This is a demo: restaurants, orders and delivery are simulated, and no payment is taken.

## Run it

You need Python 3.10 or newer.

```
git clone https://github.com/manyaamishra/twiggy-genie.git
cd twiggy-genie
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and paste in an AI key. A Gemini key is free at https://aistudio.google.com/apikey. Groq and OpenRouter also work; `.env.example` shows how.

```
python -m uvicorn app.main:app --port 8000
```

Open http://127.0.0.1:8000 and sign up. The microphone button needs Chrome or Edge.

## Try saying

- Something spicy under ₹300, in 30 minutes
- Why can't I have paneer tikka?
- Dinner for me, Aisha (Jain) and Neha (no dairy)
- Is 3 starters and 8 mains too much for 4 people?
- Kuch meetha bhejo under 150

## What it helps with

- **Ask Genie:** say what you want in your own words, and it finds dishes and fills your cart.
- **Food Detective:** each dish page shows which ingredient every labelled allergen comes from, and what the estimated nutrition means.
- **Portion check:** say how many people are eating, and it tells you if the cart looks like too much or too little, with an estimated saving.
- **Price check:** compares a dish with the same dish nearby, allowing for size. It needs at least 5 similar dishes from 3 restaurants, and otherwise says it can't judge.

Portion sizes, calories and protein are estimates, because the dataset doesn't include them.

## What keeps you safe

- **Honest search:** results match the dish itself, not the restaurant's name. If nothing matches, the app says why.
- **Diet and allergies:** unsafe dishes are left out of searches and menus, and refused by the cart.
- **Other allergies:** pick Other to type your own, such as garlic. These are matched against each dish's typical ingredients. If we can't check one, the app says so before you order.
- **Only you can order in the web app:** Genie has no tool that places an order. You tap Yes on the order card.
- **Changed carts:** a confirmation works once, expires after 5 minutes, and stops working if the cart changes.
- **Large orders:** anything over ₹2,000 needs a second confirmation.
- **Group orders:** your restrictions come from your profile. Your friends' come from what you type, so read the "Checked for" box before ordering.

Dish data is made up, and descriptions, ingredients and nutrition are estimates for a typical recipe. Do not rely on any of it for a real allergy.

## How it fits together

| File | What it does |
| --- | --- |
| `app/core.py` | Every rule: accounts, safety checks, cart, orders |
| `app/features.py` | "Why not" swaps, group planning, portion check and price check |
| `app/agent.py` | The chat agent and its tools |
| `app/rest.py` | REST API and web page routes |
| `app/main.py` | MCP server, and the app's entry point |
| `app/static/index.html` | The web page |
| `app/static/photos/` | Dish photos and their credits |
| `data/` | Restaurants, dishes, and `dish_info.json` with descriptions, ingredients and nutrition |

Other AI apps can connect to the MCP server at `/mcp` with an `Authorization: Bearer <token>` header. Unlike the web chat, it does have a `place_order` tool, which needs a valid confirmation id. The connected app is responsible for asking you first.

## Settings

Set these in `.env`:

| Name | Default | Meaning |
| --- | --- | --- |
| `LLM_API_KEY` | none | Your AI key (needed for chat) |
| `LLM_BASE_URL` | Gemini | Any service that uses the OpenAI chat format |
| `LLM_MODEL` | `gemini-2.5-flash` | Model name |
| `CHAT_DAILY_LIMIT` | `300` | Most chat messages a day, for all users together |
| `DB_PATH` | `twiggy.db` | Where accounts and orders are stored |
| `ENFORCE_HOURS` | off | Set to `1` to respect restaurant opening hours |
| `STAGE_SECONDS` | `60` | Seconds between simulated delivery steps |

## Put it online

1. Sign in at https://dashboard.render.com with GitHub.
2. Choose New, then Blueprint, and pick this repo. Render reads `render.yaml`.
3. Paste your `LLM_API_KEY` when asked, then deploy.

On Render's free plan the app sleeps after 15 idle minutes and takes about a minute to wake. **Accounts and orders are erased each time it sleeps or restarts.** To keep them, use a paid plan with a disk and point `DB_PATH` to it.

Usage limits: 30 chat messages an hour per person, 10 login attempts per email in 15 minutes, and 60 new accounts an hour.

## Test it

```
python run_tests.py
```

This uses a temporary server and database. It needs no AI key and leaves your own data alone.

The test-account route `/api/eval/token` is off unless `ALLOW_TEST_USERS=1`. Never set that online.

## Test login

There is no shared test account. Choose **Sign up** and use any made-up email and password; no email is sent. The free host erases accounts when it sleeps or restarts, so sign up again if a login stops working.

## Feature status

| Feature | Status |
| --- | --- |
| Accounts, diet, allergies and budget | Works |
| Search, dish details, cart and orders | Works |
| Genie chat | Works, needs an AI key |
| Swaps, group orders, portion check and price check | Works |
| MCP server for other AI apps | Works |
| Nutrition, ingredients and portions | Estimates |
| Delivery and payment | Delivery is simulated, and no payment is taken |
| Voice input | Built, not tested |
| Editing the whole profile, password reset | Not built |

## AI usage log

- **In the app:** Gemini (`gemini-2.5-flash`) powers the Genie chat.
- **While building:** Claude Code was used heavily for code, page design, tests, bug fixes, dish estimates and documentation. Commits marked `Co-Authored-By: Claude` show where it was credited.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the design and trade-offs.

## Credits

Photos are from Wikimedia Commons and show similar dishes. Each author, licence and source is in `app/static/photos/credits.json` and linked on the dish page. The layout is inspired by Swiggy Dineout. Twiggy is a demo and is not connected to Swiggy.
