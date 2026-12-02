# ContentWebApp Staging Deployment Guide

## 1. How staging deploys

Staging runs on kube-dev, not Render/Fly.io. A push to `a4i/staging` runs `.github/workflows/build-staging-images.yml`, which builds the `content-webapp` Docker image and pushes `ghcr.io/a4i-tech/seeds/content-webapp:staging`. ArgoCD Image Updater on kube-dev watches that tag and rolls the new digest out automatically, no manual deploy step.

## 2. Runtime Configuration
The image holds no configuration. The deployment mounts one file, `env.js`, at `/usr/share/nginx/html/env.js`. The file must be readable by uid 101. Production on Azure App Service needs a file mount for it.
```
window.__ENV__ = {
  REACT_APP_API_BASE_URL: "<value>",
  REACT_APP_UMAMI_URL: "<value>",
  REACT_APP_UMAMI_WEBSITE_ID: "<value>",
};
```
`REACT_APP_API_BASE_URL` is required. The app stops with `Missing REACT_APP_API_BASE_URL in /env.js` when it is absent. The two Umami keys are optional. Missing or empty turns Umami off.

To add a new value, add a key to the mounted file and read it from `window.__ENV__` in `src/config/env.ts`. The image does not change.

If the file is not mounted, `/env.js` returns 404 and the app does not start.

nginx still reads one container environment variable, `REACT_APP_GOOGLE_SITE_VERIFICATION`. It writes the Google site verification tag into every HTML page. If this variable is unset, nginx exits at start with `unknown "react_app_google_site_verification" variable`.

Every browser can read `env.js`. Never put a secret in it.

Set each value in every environment before the first deploy of this image. Take the value from the old GitHub variable or secret in this table.

| Key | Old GitHub variable or secret (value source) |
|---|---|
| `REACT_APP_API_BASE_URL` | CONTENT_WEBAPP_REACT_APP_API_BASE_URL (prod), CONTENT_WEBAPP_REACT_APP_API_BASE_URL_STAGING (staging) |
| `REACT_APP_UMAMI_URL` | CONTENT_WEBAPP_UMAMI_URL |
| `REACT_APP_UMAMI_WEBSITE_ID` | CONTENT_WEBAPP_UMAMI_WEBSITE_ID (prod), CONTENT_WEBAPP_UMAMI_WEBSITE_ID_STAGING (staging) |

To change one, edit the mounted file where the container runs and restart the container.

## 3. Testing Endpoints

Staging URL comes from the `content-webapp` Ingress on kube-dev — check ArgoCD or `kubectl -n seeds get ingress`.

## 4. Staging Isolation

Kube-dev's `seeds` namespace runs its own backend, DB, and secrets (`infra-ops` `partners/seeds/`), separate from production.

## 5. Troubleshooting

- Check the GitHub Actions run for `build-staging-images.yml` for build/push failures.
- Check ArgoCD for the `content-webapp` Application's sync status on kube-dev.
- `kubectl -n seeds logs` on the `seeds-content-webapp` pod for runtime errors.

---
For further help, see the `infra-ops` repo or contact your admin.
