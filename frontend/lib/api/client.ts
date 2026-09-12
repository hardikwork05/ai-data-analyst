/**
 * Axios HTTP client instance.
 *
 * This is the single Axios instance used by all TanStack Query hooks in
 * `lib/api/`. It is configured with the backend base URL from the
 * environment variable `NEXT_PUBLIC_API_URL`.
 *
 * Authentication headers are added in T-009 (Auth.js integration) via a
 * request interceptor on this instance. Do NOT add auth logic here yet.
 *
 * Usage:
 *   import { apiClient } from "@/lib/api/client";
 *   const data = await apiClient.get("/api/v1/datasets");
 */

import axios from "axios";

const baseURL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const apiClient = axios.create({
  baseURL,
  headers: {
    "Content-Type": "application/json",
  },
});

// ---------------------------------------------------------------------------
// Request interceptor — auth header injected in T-009
// ---------------------------------------------------------------------------
// apiClient.interceptors.request.use((config) => {
//   const token = getSession(); // resolved in T-009
//   if (token) {
//     config.headers.Authorization = `Bearer ${token}`;
//   }
//   return config;
// });
