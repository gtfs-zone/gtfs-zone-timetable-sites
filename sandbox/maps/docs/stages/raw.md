# Stages raw and pairs

## raw

- One service date (`date`, a weekday; a date with no service raises).
  Patterns = a route's trips with one stop sequence, after dropping stops
  that would need over 500 km/h; each takes its most used shape and its
  direction_id. Patterns under `share` of their direction's trips are
  dropped (`share` issue).
- Routes touching `bbox` are kept whole; the frame is the bbox center.
- The feed's routes of the `feed` group's types (tram `0`, subway `1`,
  rail `2`, bus `3`; all by default) are parsed once per zip and pickled
  in `sandbox/cache/`, one pickle per set of types.

## pairs

- From the old sandbox (`maps_prev/pairs.py`), params `pair`, `across`,
  `k`, `skip`, `slack`, `twin` in m.
- A is direction 0, B direction 1, each its busiest pattern; B is laid
  reversed along A's line. A route with one direction is skipped (issue).
- A pair: stops whose along distance is within `pair` and within k x the
  gap to the next stop, across distance within `across`, keeping monotone
  order. Each unmatched A stop's nearest B stop is a reject with its reason.
- `twin`: a stop in several pairs keeps them when its partners are within
  twin of each other (shared, e.g. Melnea Cass, South Station), else all
  are `conflict` rejects, one issue per contested stop (Ruggles 17870,
  partners 43 m apart).
- Pair groups (union-find over pairs) are snapped as one stop by match.
- Defaults pair 40, across 30, slack 10 were guesses; params.json has the
  human's values.
