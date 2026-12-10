export type ItemCategory =
  | 'produce'
  | 'dairy'
  | 'meat'
  | 'seafood'
  | 'beverages'
  | 'leftovers'
  | 'condiments'
  | 'other'

export interface User {
  id: string
  email: string
  display_name?: string | null
}

export interface InventoryItem {
  id: string
  refrigerator_id: string
  name: string
  quantity: number
  unit: string
  category: ItemCategory
  expires_on: string | null
  location: string
  notes?: string | null
  created_at: string
  updated_at: string
}

export interface InventoryItemInput {
  name: string
  quantity: number
  unit: string
  category: ItemCategory
  expires_on?: string | null
  location: string
  notes?: string | null
}

export interface InventoryEvent {
  id: string
  refrigerator_id: string
  item_id?: string | null
  event_type: string
  summary: string
  created_at: string
}

export interface DashboardStats {
  total_items: number
  expiring_soon: number
  expired: number
  categories: Record<string, number>
  recent_activity: InventoryEvent[]
  expiring_items: InventoryItem[]
  expired_items: InventoryItem[]
}

export interface AuthResponse {
  access_token: string
  token_type: string
  user: User
  mock: boolean
}

export interface Detection {
  id: string
  name: string
  category: ItemCategory
  quantity: number
  unit: string
  confidence: number
  accepted: boolean
  role?: 'add' | 'matched' | string
}

export interface RemovalCandidate {
  item_id: string
  name: string
  quantity: number
  unit: string
  category: ItemCategory
  accepted: boolean
}

export interface UnchangedItem {
  item_id: string
  name: string
  matched_label: string
}

export interface AnalyzeResponse {
  scan_session_id: string
  detections: Detection[]
  provider: string
  mock: boolean
  message: string
  to_remove: RemovalCandidate[]
  unchanged: UnchangedItem[]
  reconciliation_message: string
}

export interface ConfirmResponse {
  scan_session_id: string
  added: InventoryItem[]
  removed: InventoryItem[]
  rejected_count: number
  message: string
}

export interface RecipeIngredient {
  name: string
  quantity: number
  unit: string
  optional: boolean
  have: boolean
  matched_inventory_name?: string | null
}

export interface RecipeSummary {
  id: string
  title: string
  description: string
  minutes: number
  tags: string[]
  have_count: number
  need_count: number
  optional_missing: number
  match_ratio: number
  provider: string
}

export interface RecipeDetail extends RecipeSummary {
  ingredients: RecipeIngredient[]
  steps: string[]
  shopping_list: string[]
}

export interface RecipeListResponse {
  recipes: RecipeSummary[]
  inventory_count: number
  provider: string
  message: string
}

export type NotificationKind = 'expired' | 'expiring' | 'activity' | 'tip' | string

export interface AppNotification {
  id: string
  title: string
  body: string
  kind: NotificationKind
  read: boolean
  created_at: string
  href?: string | null
}

export interface NotificationListResponse {
  notifications: AppNotification[]
  unread_count: number
  message: string
}

export const CATEGORIES: ItemCategory[] = [
  'produce',
  'dairy',
  'meat',
  'seafood',
  'beverages',
  'leftovers',
  'condiments',
  'other',
]
