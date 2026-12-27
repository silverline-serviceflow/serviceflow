/**
 * Staff authentication, role, and session types aligned with `app_user` and `role`.
 */

export type StaffRoleCode = "MANAGER" | "TECHNICIAN" | "FRONT_DESK";

export interface RoleDefinition {
  role_id: string;
  role_name: StaffRoleCode;
  description?: string | null;
}

export interface StaffUser {
  user_id: string;
  full_name: string;
  email: string;
  username: string;
  phone?: string | null;
  is_active: boolean;
  roles: StaffRoleCode[];
  created_at: string;
  last_login_at?: string | null;
}

export interface LoginRequest {
  identifier: string;
  password: string;
}

export interface AuthSession {
  access_token: string;
  token_type: string;
  expires_at?: string;
  user: StaffUser;
}
