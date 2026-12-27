# Architecture

## Diagram

```mermaid
flowchart LR
  Page[Web page] -->|REST /api| Rest[rest.py]
  Other[Other AI apps] -->|MCP /mcp| Main[main.py]
  Rest --> Agent[agent.py: Genie]
  Agent <-->|chat and tool calls| LLM[Gemini API]
  Agent --> Core
  Agent --> Features
  Rest --> Core[core.py: every rule]
  Rest --> Features[features.py: swaps, groups, portions, prices]
  Main --> Core
  Main --> Features
  Features --> Core
  Core --> DB[(SQLite)]
  Core --> Data[(JSON dataset)]
```

One Python process serves everything. The web page, Genie and MCP all go through `core.py`, so none of them can skip a rule.

## How a chat order works

1. The page sends the message to `/api/chat`.
2. Genie sends it to Gemini with a list of tools. Gemini asks for tools and the code runs them, for at most 8 rounds.
3. `core.py` filters every result by diet and allergy, and refuses unsafe dishes whatever the AI asks.
4. `preview_order` returns a confirmation id, and the page shows an order card.
5. Only the person's tap on **Yes** calls `/api/orders`. Genie has no tool that places an order.

## Data model

| Table | Columns | Notes |
| --- | --- | --- |
| `users` | id, email, pw_hash, profile | Profile is JSON: diet, city, allergens, budget. Passwords use scrypt with a salt |
| `tokens` | token_hash, user_id | Only a hash of each login token is stored |
| `carts` | user_id, dish_id, qty | One restaurant at a time |
| `confirmations` | id, user_id, cart, expires, used | Works once, for 5 minutes, and only if the cart is unchanged |
| `orders` | id, user_id, cart, total, created, cancelled | Status is worked out from the time since `created` |
| `chats` | user_id, messages | About the last 40 messages |

Read-only files: `restaurants.json` (120), `dishes.json` (3,000), and `dish_info.json`, which has estimated details for the 46 kinds of dish.

## Safety rules

- **Labelled allergens** are checked on every dish. **Typed allergies** are matched to typical ingredients. If one can't be checked, the app says so.
- **Vague labels block too:** a dish that only says "fish" is hidden from someone avoiding salmon.
- **Orders over ₹2,000** need a second confirmation.
- **Limits** apply to logins, signups and chat messages.

## Trade-offs

| Choice | Why | Cost |
| --- | --- | --- |
| SQLite | No setup, one file | One server only, and erased on the free host's restarts |
| Rules in code, not in the prompt | The AI can be wrong or tricked | More code to write and test |
| Plain HTML and JavaScript | No build step | One large page file |
| Any OpenAI-style AI service | Easy to switch provider | Uses only features they all share |
| Estimated nutrition and portions | The dataset has none | Not reliable for medical use |
| Usage limits in memory | Simple | Reset on restart |
| Simulated delivery status | No real restaurants | Demo only |

## What comes next

Move to Postgres so accounts last, let people edit their whole profile, and add password reset.
