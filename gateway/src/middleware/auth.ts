import crypto from "crypto";
import fs from "fs";
import path from "path";
import { NextFunction, Request, Response } from "express";

export interface AuthenticatedUser {
  user_id: string;
  tenant_id: string;
  roles: string[];
  can_approve_hitl?: boolean;
}

export interface AuthenticatedRequest extends Request {
  authUser?: AuthenticatedUser;
}

interface UsersRbacFile {
  users: Array<{
    user_id: string;
    tenant_id: string;
    roles: string[];
    can_approve_hitl?: boolean;
  }>;
}

function resolveUsersRbacPath(): string {
  if (process.env.USERS_RBAC_PATH) {
    return path.resolve(process.env.USERS_RBAC_PATH);
  }
  const repoRelative = path.resolve(
    __dirname,
    "../../../app/data/users_rbac.json"
  );
  if (fs.existsSync(repoRelative)) {
    return repoRelative;
  }
  return "/app/data/users_rbac.json";
}

function loadUsersMap(): Map<string, AuthenticatedUser> {
  const filePath = resolveUsersRbacPath();
  if (!fs.existsSync(filePath)) {
    return new Map();
  }
  const raw = fs.readFileSync(filePath, "utf-8");
  const parsed = JSON.parse(raw) as UsersRbacFile;
  const map = new Map<string, AuthenticatedUser>();
  for (const user of parsed.users || []) {
    map.set(user.user_id, {
      user_id: user.user_id,
      tenant_id: user.tenant_id,
      roles: user.roles || [],
      can_approve_hitl: Boolean(user.can_approve_hitl),
    });
  }
  return map;
}

function verifyHs256Jwt(
  token: string,
  secret: string
): Record<string, unknown> | null {
  const parts = token.split(".");
  if (parts.length !== 3) {
    return null;
  }
  const [headerB64, payloadB64, sigB64] = parts;
  const signingInput = `${headerB64}.${payloadB64}`;
  const expectedSig = crypto
    .createHmac("sha256", secret)
    .update(signingInput)
    .digest();

  const actualSig = Buffer.from(sigB64, "base64url");
  if (
    expectedSig.length !== actualSig.length ||
    !crypto.timingSafeEqual(expectedSig, actualSig)
  ) {
    return null;
  }

  const payload = JSON.parse(
    Buffer.from(payloadB64, "base64url").toString("utf-8")
  ) as Record<string, unknown>;

  if (typeof payload.exp === "number" && Date.now() / 1000 > payload.exp) {
    return null;
  }
  return payload;
}

/**
 * Validates Bearer JWT or local mock session token against users_rbac.json,
 * strips untrusted identity fields from req.body, and injects trusted headers.
 */
export function authMiddleware(
  req: AuthenticatedRequest,
  res: Response,
  next: NextFunction
): void {
  const authHeader = req.headers.authorization;
  if (!authHeader || !authHeader.startsWith("Bearer ")) {
    res.status(401).json({ error: "Missing or invalid Authorization Bearer token." });
    return;
  }

  const token = authHeader.slice("Bearer ".length).trim();
  const usersMap = loadUsersMap();
  const jwtSecret = process.env.JWT_SECRET;

  let resolvedUser: AuthenticatedUser | undefined;

  if (token.split(".").length === 3 && jwtSecret) {
    const claims = verifyHs256Jwt(token, jwtSecret);
    if (!claims) {
      res.status(401).json({ error: "Invalid or expired JWT token." });
      return;
    }
    const uid = String(claims.user_id || claims.sub || "").trim();
    const dbUser = usersMap.get(uid);
    if (dbUser) {
      resolvedUser = dbUser;
    } else if (uid && typeof claims.tenant_id === "string" && Array.isArray(claims.roles)) {
      resolvedUser = {
        user_id: uid,
        tenant_id: claims.tenant_id,
        roles: claims.roles.map(String),
      };
    }
  } else {
    // Local testing mode: Bearer <user_id> or Bearer mock:<user_id>
    const mockId = token.startsWith("mock:") ? token.slice(5).trim() : token;
    resolvedUser = usersMap.get(mockId);
  }

  if (!resolvedUser) {
    res.status(403).json({ error: "Unknown or unauthorized user session." });
    return;
  }

  // Never trust tenant_id / user_id / user_roles sent in the raw client body.
  if (req.body && typeof req.body === "object") {
    delete req.body.tenant_id;
    delete req.body.user_id;
    delete req.body.user_roles;
    delete req.body.user_context;
  }

  req.authUser = resolvedUser;
  req.headers["x-tenant-id"] = resolvedUser.tenant_id;
  req.headers["x-user-id"] = resolvedUser.user_id;
  req.headers["x-user-roles"] = JSON.stringify(resolvedUser.roles);

  next();
}
