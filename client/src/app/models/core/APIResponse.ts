export interface ApiResponse<T> {
  response: T;
  details: string;
  message?: string;
  message_params?: Record<string, unknown>;
  validation?: { field: string; message: string }[];
}
