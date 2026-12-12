# AKVA CLUB — frontend

React 19 + TypeScript + Vite, Node ≥ 24. Окремий package/lockfile; backend не потрібен для головного екрана.

```sh
npm --prefix frontend ci
npm --prefix frontend run dev     # http://127.0.0.1:5173, proxy /api → 127.0.0.1:8000
npm --prefix frontend run build   # tsc --noEmit && vite build → frontend/dist
```

## Структура

| Шлях | Що |
| --- | --- |
| `src/api/types.ts` | типи за 05-api-contract (SDL + JSON); після CONTRACT_READY звірити з `contracts/types.ts` |
| `src/api/client.ts`, `live.ts`, `errors.ts` | GraphQL-клієнт із CSRF, DomainError |
| `src/store.tsx` | стан проєктів (ще не підключений) |
| `src/board/` | головний екран: `Board.tsx` (доска, польот), `engine.ts` (камера/розкриття), `sections.tsx` (6 розділів), `AskBox.tsx` (поле треку) |
| `src/features/*.tsx` | заготовки розділів Бриф/Креатори/План/Чернетка/Бюджет/Відео |
| `src/ui.tsx`, `src/lib/format.ts` | примітиви й форматування |

Старт: лише поле — посилання або WAV/MP3. Після нього навколо центру з’являються 6 карток; клік — політ камери в розділ, `Esc`/«Дошка»/«Назад» браузера — повернення. Анімації на WAAPI + `d3-interpolate` (HACKATHON_GUIDE §8–9).
