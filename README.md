# Just How Cooked

Enter the company and role you want, your college, degree, GPA and past experience, and get a Cooked Score from 0 to 100: how exposed that position is as AI advances. Live at https://justhowcooked.com.

SolidJS + Vite, served by a small Node server (`src/server.ts`).

## Build and run

```sh
npm install
npm run build
node dist/server/server.js
```

## Where things are

| Path | What |
|---|---|
| `src/` | SolidJS app, the Node server and the scoring engine (`src/engine/`) |
| `content/` | site copy and the reasoning lines, as JSON |
| `data/src/` | curated sources: schools, degree names, companies, roles |
| `scripts/data/` | the search-index pipeline |
| `scripts/ingest/` | the source ingesters behind the engine |
| `docs/ALGORITHM.md` | what the score computes and how far each term can be trusted |
| `docs/SOURCES.md` | every source the engine reads, with license and fetch date |
| `docs/DATA.md` | how the search indexes are built |

## License

MIT. See `LICENSE`.
