/**
 * Shared TypeScript type definitions.
 *
 * All types in this file mirror the backend Pydantic schemas exactly.
 * When a backend schema changes, update the corresponding type here.
 *
 * Convention:
 *   - Response shapes: match the Pydantic schema field names (snake_case)
 *   - Request props interfaces: PascalCase prefixed with I (e.g. IUploadProps)
 *   - Enums: mirror backend Literal types as TypeScript union types
 *
 * Types are added here as backend endpoints are implemented, starting in T-007.
 */

// ---------------------------------------------------------------------------
// Common
// ---------------------------------------------------------------------------

/** ISO 8601 datetime string as returned by the backend. */
export type ISODateString = string;

/** UUID string as returned by the backend. */
export type UUID = string;

// ---------------------------------------------------------------------------
// Future types are added per ticket:
//   T-007  → AuthTokenResponse, UserResponse
//   T-012  → DatasetListItem, DatasetDetail, DatasetUploadResponse
//   T-016  → DatasetProfileResult, ColumnProfileResult
//   T-019  → DashboardConfig, Panel
//   T-022  → ChatSession, ChatMessage
//   T-024  → Report
// ---------------------------------------------------------------------------
