export type UserRole = "viewer" | "clerk" | "admin";

export interface User {
  user_id: number;
  username: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface RegisterPayload {
  username: string;
  email: string;
  full_name: string;
  password: string;
}

export interface LoginPayload {
  username_or_email: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}
