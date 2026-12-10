const supabaseUrl = import.meta.env.VITE_SUPABASE_URL as string | undefined
const supabaseAnonKey = import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined
const forcedMock = import.meta.env.VITE_MOCK_MODE === 'true'

// Empty string = same-origin `/api` (Vite proxy / production). Override with VITE_API_BASE_URL if needed.
export const config = {
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '',
  supabaseUrl,
  supabaseAnonKey,
  useMock: forcedMock || !supabaseUrl || !supabaseAnonKey,
}
