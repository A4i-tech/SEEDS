if (window.__ENV__.REACT_APP_API_BASE_URL === undefined) {
  throw new Error("Missing REACT_APP_API_BASE_URL in /env.js");
}

export const APP_CONFIG = {
  BASE_URL: window.__ENV__.REACT_APP_API_BASE_URL,
};
