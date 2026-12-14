import { useId, useState, type KeyboardEvent } from "react";
import { MIN_SEARCH_LENGTH, usePlaceSearch } from "../../api/queries";
import type { Place } from "../../api/types";
import { useDebouncedValue } from "../../lib/useDebouncedValue";

const DEBOUNCE_MS = 300;

interface Props {
  label: string;
  value: Place | null;
  onChange: (place: Place | null) => void;
  error?: string;
}

/** A text field that suggests places as you type (ARIA combobox pattern). */
export function PlaceSearch({ label, value, onChange, error }: Props) {
  const id = useId();
  const listId = `${id}-list`;
  const [text, setText] = useState(value?.label ?? "");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const query = useDebouncedValue(value ? "" : text.trim(), DEBOUNCE_MS);
  const search = usePlaceSearch(query);
  const places = search.data ?? [];
  const showList = open && !value && query.length >= MIN_SEARCH_LENGTH;

  function choose(place: Place) {
    setText(place.label);
    setOpen(false);
    setActive(-1);
    onChange(place);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((i) => (places.length ? (i + step + places.length) % places.length : -1));
    } else if (event.key === "Enter" && showList && places[active]) {
      event.preventDefault();
      choose(places[active]);
    } else if (event.key === "Escape") {
      setOpen(false);
    }
  }

  return (
    <div className="relative">
      <label htmlFor={id} className="text-xs font-medium text-slate-600">
        {label}
      </label>
      <input
        id={id}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={showList}
        aria-controls={listId}
        aria-activedescendant={showList && active >= 0 ? `${id}-${active}` : undefined}
        aria-invalid={Boolean(error)}
        autoComplete="off"
        placeholder="Search a city or address"
        className={`mt-1 w-full rounded-md border px-3 py-2 text-sm ${error ? "border-red-500" : "border-slate-300"}`}
        value={text}
        onChange={(event) => {
          setText(event.target.value);
          setOpen(true);
          setActive(-1);
          if (value) onChange(null);
        }}
        onKeyDown={onKeyDown}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
      />
      {showList && (
        <ul
          id={listId}
          role="listbox"
          className="absolute z-[1100] mt-1 max-h-60 w-full overflow-auto rounded-md border border-slate-200 bg-white text-sm shadow-lg"
        >
          {search.isFetching && places.length === 0 && <li className="px-3 py-2 text-slate-500">Searching…</li>}
          {search.isError && <li className="px-3 py-2 text-red-600">{search.error.message}</li>}
          {search.isSuccess && places.length === 0 && <li className="px-3 py-2 text-slate-500">No places found.</li>}
          {places.map((place, i) => (
            <li
              key={`${place.lat},${place.lon},${place.label}`}
              id={`${id}-${i}`}
              role="option"
              aria-selected={i === active}
              className={`cursor-pointer px-3 py-2 ${i === active ? "bg-blue-50" : "hover:bg-slate-50"}`}
              // mousedown, not click: it fires before the input's blur closes the list.
              onMouseDown={(event) => {
                event.preventDefault();
                choose(place);
              }}
            >
              {place.label}
            </li>
          ))}
        </ul>
      )}
      {error ? (
        <p className="mt-1 text-xs text-red-600">{error}</p>
      ) : (
        showList && <p className="mt-1 text-xs text-slate-500">Not listed? Add a state or country, e.g. "paris tx".</p>
      )}
    </div>
  );
}
