# Hack the Flame 2.0

**Shortlisted into the top 7 at Hack the Flame 2.0.**

**Working on the search engine? Start with [HANDOFF.md](HANDOFF.md).** The rest of this page is about the frontend.

Neubrutalist frontend in React, TypeScript and Vite. It runs on sample data until a backend is connected.

```sh
npm install
npm run dev
```

## Adapting it to the problem statement

- `src/config.ts`: product name, copy, navigation, and what an "item" is called.
- `src/lib/types.ts`: the shape of the data and the status names.
- `src/styles.css`: colours and component styles.
- `/components`: every building block on one page.
- `index.html`: the initial tab title.

Add `?mock=slow`, `?mock=error` or `?mock=empty` to any page to preview those states.

## Connecting the backend

Copy `.env.example` to `.env`, set `VITE_API_URL`, and restart the dev server. All requests go through `src/lib/api.ts`.
The backend must allow requests from the frontend's origin (CORS).

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| POST | `/auth/login` | `{ email, password }` | `Session` |
| POST | `/auth/signup` | `{ name, email, password }` | `Session` |
| PATCH | `/me` | `{ name, email }` | `User` |
| GET | `/dashboard` | | `Dashboard` |
| GET | `/items` | | `Item[]`, newest first |
| POST | `/items` | `ItemInput` | `Item` |
| GET | `/items/:id` | | `Item` |
| PATCH | `/items/:id` | `ItemInput` | `Item` |
| DELETE | `/items/:id` | | 204 |
| POST | `/assistant` | `{ messages: Message[] }` | `{ reply }` |

Types are in `src/lib/types.ts`. Signed-in requests send `Authorization: Bearer <token>`.
For errors, return a 4xx or 5xx status with `{ "message": "..." }`; the message is shown to the user.
A 401 on a signed-in request logs the user out.
