# ContentWebApp

React admin and content dashboard for SEEDS: library, creation, localization, accessibility remediation, registration and analytics.

## Requirements

- Node >=22

## Setup

```
npm ci
npm run dev
```

The app reads `window.__ENV__` from `/env.js`. In dev, Vite serves `public/env.js`. In Docker, the image holds no `env.js`. The deployment mounts one at `/usr/share/nginx/html/env.js`. nginx still reads `REACT_APP_GOOGLE_SITE_VERIFICATION` from the environment and exits at start when it is missing.

`REACT_APP_UMAMI_URL` and `REACT_APP_UMAMI_WEBSITE_ID` in `env.js` turn on Umami analytics. They are optional. When either is missing or empty, the app loads no tracker and sends no events.

## Scripts

- `npm run dev` starts the Vite dev server
- `npm run build` type-checks and builds
- `npm run preview` serves the production build
- `npm run lint` runs oxlint
- `npm test` runs unit tests with coverage
- `npm run test:watch` runs unit tests in watch mode
- `npm run test:e2e` runs the Playwright e2e suite
