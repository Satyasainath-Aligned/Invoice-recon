import { LoginPayload, RegisterPayload, TokenResponse, User, UserRole } from "../types/auth";
import { apiRequest } from "./client";

export const authApi = {
  register(payload: RegisterPayload): Promise<User> {
    return apiRequest<User>(
      "/api/v1/auth/register",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      false
    );
  },

  login(payload: LoginPayload): Promise<TokenResponse> {
    return apiRequest<TokenResponse>(
      "/api/v1/auth/login",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      false
    );
  },

  me(): Promise<User> {
    return apiRequest<User>("/api/v1/auth/me");
  },

  listUsers(): Promise<User[]> {
    return apiRequest<User[]>("/api/v1/auth/users");
  },

  updateUserRole(userId: number, role: UserRole): Promise<User> {
    return apiRequest<User>(`/api/v1/auth/users/${userId}/role`, {
      method: "PATCH",
      body: JSON.stringify({ role }),
    });
  },

  updateUserStatus(userId: number, isActive: boolean): Promise<User> {
    return apiRequest<User>(`/api/v1/auth/users/${userId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ is_active: isActive }),
    });
  },
};
