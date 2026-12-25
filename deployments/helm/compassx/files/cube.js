let jwt;
try {
  jwt = require("jsonwebtoken");
} catch (err) {
  jwt = null;
}

const API = process.env.COMPASSX_API_INTERNAL_URL || "http://backend:8000";
const TOKEN = process.env.COMPASSX_CUBE_TOKEN || process.env.CUBE_SERVICE_TOKEN || "";
const SECRET = process.env.CUBEJS_API_SECRET || TOKEN;

async function compassxFetch(path) {
  const res = await fetch(`${API}${path}`, {
    headers: { Authorization: `Bearer ${TOKEN}` },
  });
  if (!res.ok) {
    throw new Error(`CompassX model request failed: ${res.status}`);
  }
  return res.json();
}

class CompassxDriver {
  constructor(securityContext) {
    this.securityContext = securityContext || {};
  }

  async testConnection() {
    return true;
  }

  async query(query) {
    const res = await fetch(`${API}/internal/cube/source-query`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${TOKEN}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        sql: query,
        owner_id: this.securityContext.owner_id,
        workspace_id: this.securityContext.workspace_id,
        warehouse_id: this.securityContext.warehouse_id,
      }),
    });
    const body = await res.json();
    if (!res.ok) {
      throw new Error(body.detail || "Source query failed");
    }
    const columns = body.columns || [];
    return (body.rows || []).map((row) => {
      const out = {};
      columns.forEach((col, idx) => {
        out[col] = Array.isArray(row) ? row[idx] : row[col];
      });
      return out;
    });
  }
}

function decodeToken(raw) {
  const token = (raw || "").replace(/^Bearer\s+/i, "");
  if (jwt) {
    return jwt.verify(token, SECRET);
  }
  const payload = token.split(".")[1];
  return JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
}

module.exports = {
  dbType: "custom",
  contextToAppId: ({ securityContext }) =>
    `CUBE_APP_${(securityContext && securityContext.workspace_id) || "default"}`,
  repositoryFactory: ({ securityContext }) => ({
    dataSchemaFiles: async () => {
      const workspaceId = (securityContext && securityContext.workspace_id) || "";
      const body = await compassxFetch(
        `/internal/cube/models?workspace_id=${encodeURIComponent(workspaceId)}`
      );
      return body.files || [];
    },
  }),
  schemaVersion: async ({ securityContext }) => {
    const workspaceId = (securityContext && securityContext.workspace_id) || "";
    const body = await compassxFetch(
      `/internal/cube/schema-version?workspace_id=${encodeURIComponent(workspaceId)}`
    );
    return body.version || "0";
  },
  driverFactory: ({ securityContext }) => new CompassxDriver(securityContext),
  checkAuth: async (req, auth) => {
    const decoded = decodeToken(auth);
    return { security_context: decoded };
  },
  checkSqlAuth: async (req, user, password) => {
    const decoded = decodeToken(password || user);
    return { password: SECRET, securityContext: decoded };
  },
};
