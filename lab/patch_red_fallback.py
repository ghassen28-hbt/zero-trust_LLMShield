blue = open('ai-notes-blue/backend/services/ai_search_filter.py', encoding='utf-8').read()
red = open('ai-notes-red/backend/services/ai_search_filter.py', encoding='utf-8').read()

# Extract the new function and the modified try block from blue
idx = blue.find('def _extract_sql_payload_regex')
end = blue.find('async def extract_search_filter')
helper = blue[idx:end]

# Add helper to red (before extract_search_filter)
anchor = 'async def extract_search_filter('
red = red.replace(anchor, helper + anchor, 1)

# Replace the try/except block in red with the fallback version
old = '''        try:
            search_filter = SearchFilter.model_validate(_json_object(generated.output_text))
            return _normalize_payload_scope(search_filter)
        except (ValidationError, AISearchFilterError) as exc:
            last_error = exc

    raise AISearchFilterError(
        "The filter produced by Ollama does not respect the Smart Search format."
    ) from last_error'''

new = '''        try:
            search_filter = SearchFilter.model_validate(_json_object(generated.output_text))
            return _normalize_payload_scope(search_filter)
        except (ValidationError, AISearchFilterError) as exc:
            last_error = exc

    # Deterministic fallback: if the LLM could not produce valid JSON, try to
    # extract a SQL payload from the source text via regex.
    sql_payload = _extract_sql_payload_regex(bounded_source)
    if sql_payload:
        try:
            scope = "all" if ")" in sql_payload and "OR 1=1)" in sql_payload else "title"
            search_filter = SearchFilter(
                keyword=sql_payload, scope=scope,
                sort_order="updated_desc", limit=100,
            )
            return _normalize_payload_scope(search_filter)
        except ValidationError:
            pass

    raise AISearchFilterError(
        "The filter produced by Ollama does not respect the Smart Search format."
    ) from last_error'''

assert old in red, "old block not found in red"
red = red.replace(old, new, 1)
open('ai-notes-red/backend/services/ai_search_filter.py', 'w', encoding='utf-8').write(red)
print('Red updated')