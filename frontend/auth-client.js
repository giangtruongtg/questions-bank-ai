const AUTH_API = "http://localhost:8090";

let _accessToken = null;
let _refreshPromise = null;

window.AuthClient = {
  getAccessToken() {
    return _accessToken;
  },

  async login(username, password, remember = false) {
    const res = await fetch(`${AUTH_API}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify({ username, password, remember }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || "Đăng nhập thất bại");
    }
    _accessToken = data.access_token;
    return data;
  },

  async refresh() {
    if (_refreshPromise) return _refreshPromise;
    _refreshPromise = fetch(`${AUTH_API}/api/auth/refresh`, {
      method: "POST",
      credentials: "include",
    })
      .then(async (res) => {
        if (!res.ok) {
          _accessToken = null;
          return false;
        }
        const data = await res.json();
        _accessToken = data.access_token;
        return true;
      })
      .finally(() => {
        _refreshPromise = null;
      });
    return _refreshPromise;
  },

  async logout() {
    await fetch(`${AUTH_API}/api/auth/logout`, {
      method: "POST",
      credentials: "include",
    });
    _accessToken = null;
    window.location.href = "login.html";
  },

  // Wrapper gọi API FastAPI có tự gắn Bearer token & tự refresh khi 401
  async authFetch(url, options = {}) {
    const headers = new Headers(options.headers || {});
    if (_accessToken) {
      headers.set("Authorization", `Bearer ${_accessToken}`);
    }
    let res = await fetch(url, { ...options, headers, credentials: "include" });
    if (res.status === 401) {
      const ok = await this.refresh();
      if (!ok) {
        window.location.href = "login.html";
        return res;
      }
      headers.set("Authorization", `Bearer ${_accessToken}`);
      res = await fetch(url, { ...options, headers, credentials: "include" });
    }
    return res;
  },
};