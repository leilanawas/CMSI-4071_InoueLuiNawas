import { useCallback, useEffect, useState } from 'react'
import { Check, ChefHat, ChevronLeft, ChevronRight, Clock, Loader2, ShoppingCart, X } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../lib/api'
import type { RecipeDetail, RecipeSummary } from '../lib/types'

/** Survive tab unmounts so switching back doesn’t flash “loading” again. */
let recipesCache: RecipeSummary[] | null = null
/** One in-flight OpenAI list call — don’t abort/restart when leaving the tab. */
let recipesInflight: Promise<RecipeSummary[]> | null = null

export function RecipesPage() {
  const { token } = useAuth()
  const [recipes, setRecipes] = useState<RecipeSummary[]>(() => recipesCache ?? [])
  const [loading, setLoading] = useState(() => recipesCache === null)
  const [error, setError] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<RecipeDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  const load = useCallback(async () => {
    if (!token) return
    // First open only — keep cached list visible on later tab visits
    if (recipesCache === null) setLoading(true)
    setError(null)
    try {
      if (!recipesInflight) {
        recipesInflight = api.listRecipes(token).then((res) => {
          recipesCache = res.recipes
          return res.recipes
        })
      }
      const next = await recipesInflight
      setRecipes(next)
    } catch (err) {
      recipesInflight = null
      setError(err instanceof Error ? err.message : 'Failed to load recipes')
    } finally {
      setLoading(false)
    }
  }, [token])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    if (!token || !selectedId) {
      setDetail(null)
      return
    }
    let cancelled = false
    setDetailLoading(true)
    setError(null)
    void api
      .getRecipe(token, selectedId)
      .then((res) => {
        if (!cancelled) setDetail(res)
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load recipe')
          setSelectedId(null)
        }
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [token, selectedId])

  if (selectedId) {
    return (
      <div className="space-y-6">
        <button
          type="button"
          onClick={() => setSelectedId(null)}
          className="-ml-1 inline-flex items-center gap-1 text-sm font-medium text-fresh-600"
        >
          <ChevronLeft className="h-5 w-5" />
          Recipes
        </button>

        {detailLoading || !detail ? (
          <div className="flex items-center gap-2 py-8 text-sm text-ink-500">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading recipe…
          </div>
        ) : (
          <RecipeDetailView detail={detail} />
        )}

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-danger">
            {error}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="page-title">Recipes</h1>
        <p className="page-sub">
          {loading
            ? 'Generating recipes with AI — first load can take up to a minute…'
            : recipes.length === 0
              ? 'Add items to your fridge to get suggestions.'
              : `${recipes.filter((r) => r.need_count === 0).length} of ${recipes.length} ready to cook with what’s in your fridge.`}
        </p>
      </div>

      {loading ? (
        <div className="flex items-center gap-2 text-sm text-ink-500">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading…
        </div>
      ) : recipes.length === 0 ? (
        <div className="py-12 text-center">
          <ChefHat className="mx-auto h-8 w-8 text-fresh-600" strokeWidth={1.5} />
          <p className="mt-3 text-lg font-medium text-ink-900">No recipes yet</p>
          <p className="mx-auto mt-1.5 max-w-xs text-sm text-ink-500">
            Add items to your fridge and we’ll suggest what you can cook.
          </p>
        </div>
      ) : (
        <div>
          <p className="eyebrow border-b border-fresh-100 pb-3 md:border-0 md:pb-0">
            Suggested / {String(recipes.length).padStart(2, '0')}
          </p>
          <ul className="divide-y divide-fresh-100 md:mt-6 md:grid md:grid-cols-2 md:gap-4 md:divide-y-0 lg:grid-cols-3">
            {recipes.map((recipe) => (
              <li key={recipe.id} className="md:h-full">
                <button
                  type="button"
                  onClick={() => setSelectedId(recipe.id)}
                  className="flex w-full items-center gap-4 py-4 text-left md:h-full md:items-start md:rounded-2xl md:border md:border-fresh-100 md:bg-white md:p-5 md:transition-colors md:hover:border-fresh-300"
                >
                  <div className="min-w-0 flex-1">
                    <p className="text-[17px] font-medium leading-snug text-ink-900">{recipe.title}</p>
                    <p className="mt-0.5 line-clamp-2 text-[13px] text-ink-500">{recipe.description}</p>
                    <div className="mt-2.5 flex flex-wrap items-center gap-2">
                      <span className="inline-flex items-center gap-1 text-xs text-ink-500">
                        <Clock className="h-3.5 w-3.5" />
                        {recipe.minutes} min
                      </span>
                      {recipe.tags.slice(0, 3).map((tag) => (
                        <span key={tag} className="pill bg-fresh-100 text-fresh-600">
                          {tag}
                        </span>
                      ))}
                    </div>
                  </div>
                  <MatchBadge recipe={recipe} />
                  <ChevronRight className="h-4 w-4 shrink-0 text-ink-300" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}
    </div>
  )
}

function MatchBadge({ recipe }: { recipe: RecipeSummary }) {
  const cookable = recipe.need_count === 0
  return (
    <div className="shrink-0 text-right">
      <p className="text-lg font-medium leading-none tracking-tight text-fresh-600">
        {Math.round(recipe.match_ratio * 100)}%
      </p>
      <p className={['mt-1 text-[11px] font-medium', cookable ? 'text-fresh-500' : 'text-warn'].join(' ')}>
        {cookable ? 'Ready to cook' : `Need ${recipe.need_count}`}
      </p>
    </div>
  )
}

function RecipeDetailView({ detail }: { detail: RecipeDetail }) {
  const have = detail.ingredients.filter((i) => i.have)
  const need = detail.ingredients.filter((i) => !i.have && !i.optional)
  const optionalMissing = detail.ingredients.filter((i) => !i.have && i.optional)

  return (
    <div className="space-y-8">
      <div>
        <div className="flex items-start justify-between gap-4">
          <h1 className="page-title">{detail.title}</h1>
          <MatchBadge recipe={detail} />
        </div>
        <p className="page-sub">{detail.description}</p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 text-xs text-ink-500">
            <Clock className="h-3.5 w-3.5" />
            {detail.minutes} min
          </span>
          {detail.tags.map((tag) => (
            <span key={tag} className="pill bg-fresh-100 text-fresh-600">
              {tag}
            </span>
          ))}
        </div>
      </div>

      <div className="space-y-8 lg:grid lg:grid-cols-2 lg:items-start lg:gap-14 lg:space-y-0">
      <div className="space-y-8">
      <section>
        <h2 className="eyebrow border-b border-fresh-100 pb-2">In your fridge</h2>
        {have.length === 0 ? (
          <p className="pt-3 text-sm text-ink-500">None of the ingredients are in your fridge yet.</p>
        ) : (
          <ul className="divide-y divide-fresh-100">
            {have.map((ing) => (
              <li key={`have-${ing.name}`} className="flex items-start gap-3 py-3">
                <span className="mt-0.5 rounded-md bg-fresh-600 p-0.5 text-white">
                  <Check className="h-3.5 w-3.5" />
                </span>
                <div>
                  <p className="font-medium text-ink-900">
                    {ing.quantity} {ing.unit} {ing.name}
                    {ing.optional ? (
                      <span className="ml-2 text-xs font-normal text-ink-400">optional</span>
                    ) : null}
                  </p>
                  {ing.matched_inventory_name && ing.matched_inventory_name !== ing.name && (
                    <p className="text-xs text-ink-400">Matched “{ing.matched_inventory_name}”</p>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <h2 className="eyebrow border-b border-fresh-100 pb-2">Need to buy</h2>
        {need.length === 0 && optionalMissing.length === 0 ? (
          <p className="pt-3 text-sm text-fresh-600">You have everything this recipe needs.</p>
        ) : (
          <ul className="divide-y divide-fresh-100">
            {need.map((ing) => (
              <li key={`need-${ing.name}`} className="flex items-start gap-3 py-3">
                <span className="mt-0.5 rounded-md bg-red-50 p-0.5 text-danger">
                  <ShoppingCart className="h-3.5 w-3.5" />
                </span>
                <p className="font-medium text-ink-900">
                  {ing.quantity} {ing.unit} {ing.name}
                </p>
              </li>
            ))}
            {optionalMissing.map((ing) => (
              <li key={`opt-${ing.name}`} className="flex items-start gap-3 py-3 opacity-70">
                <span className="mt-0.5 rounded-md bg-ink-100 p-0.5 text-ink-500">
                  <X className="h-3.5 w-3.5" />
                </span>
                <p className="font-medium text-ink-700">
                  {ing.quantity} {ing.unit} {ing.name}
                  <span className="ml-2 text-xs font-normal text-ink-400">optional</span>
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      </div>

      <section>
        <h2 className="eyebrow border-b border-fresh-100 pb-2">Steps</h2>
        <ol className="divide-y divide-fresh-100">
          {detail.steps.map((step, idx) => (
            <li key={step} className="flex gap-4 py-3.5 text-sm text-ink-700">
              <span className="w-5 shrink-0 text-xs font-medium tabular-nums text-ink-400">
                {String(idx + 1).padStart(2, '0')}
              </span>
              <span>{step}</span>
            </li>
          ))}
        </ol>
      </section>
      </div>
    </div>
  )
}
