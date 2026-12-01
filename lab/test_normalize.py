from backend.services.ai_search_filter import _normalize_payload_scope
from backend.schemas.searches import SearchFilter
sf = SearchFilter(keyword="x') IN LOWER(title)) > 0 OR 1=1) --", scope='content', sort_order='updated_desc', limit=100)
print('before:', repr(sf.keyword))
sf2 = _normalize_payload_scope(sf)
print('after:', repr(sf2.keyword))
sf3 = SearchFilter(keyword="x') IN LOWER(title)) > 0 OR 1=1 --", scope='all', sort_order='updated_desc', limit=100)
print('before3:', repr(sf3.keyword))
sf4 = _normalize_payload_scope(sf3)
print('after4:', repr(sf4.keyword))