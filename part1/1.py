import re
from urllib.parse import urljoin
import requests as rq
from bs4 import BeautifulSoup
from env import URL

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}


def get_soup(target_url: str) -> BeautifulSoup:
    resp = rq.get(target_url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    return BeautifulSoup(resp.text, "lxml")


def collect_movie_links(afisha_url: str) -> list[str]:
    soup = get_soup(afisha_url)
    links = []
    seen = set()

    for a_tag in soup.select("a[href]"):
        href = (a_tag.get("href") or "").strip()
        if not href.startswith("/afisha/") or href == "/afisha/":
            continue
        full_url = urljoin(afisha_url, href)
        if full_url not in seen:
            seen.add(full_url)
            links.append(full_url)

    return links


def extract_age_rating(text: str) -> str:
    match = re.search(r"(?:^|[\s,(])(0\+|6\+|12\+|16\+|18\+)(?:$|[\s),.;:!?])", text)
    if match:
        return match.group(1)
    return "Нет возрастного ограничения"


def extract_prices(soup: BeautifulSoup, full_text: str) -> list[float]:
    prices = []

    for el in soup.select("[data-price], [class*='price'], [class*='cost']"):
        attr_val = el.get("data-price")
        if attr_val:
            cleaned_attr = re.sub(r"[^\d.,]", "", str(attr_val)).replace(",", ".")
            if cleaned_attr:
                try:
                    val = float(cleaned_attr)
                    if 1.0 <= val <= 500.0:
                        prices.append(val)
                except ValueError:
                    pass

        el_text = el.get_text(" ", strip=True)
        for m in re.findall(r"(\d+(?:[.,]\d+)?)\s*(?:руб\.?|BYN|р\.|Br)", el_text, flags=re.IGNORECASE):
            try:
                val = float(m.replace(",", "."))
                if 1.0 <= val <= 500.0:
                    prices.append(val)
            except ValueError:
                pass

    if not prices:
        for m in re.findall(r"(\d+(?:[.,]\d+)?)\s*(?:руб\.?|BYN|р\.|Br)", full_text, flags=re.IGNORECASE):
            try:
                val = float(m.replace(",", "."))
                if 1.0 <= val <= 500.0:
                    prices.append(val)
            except ValueError:
                pass

    # Убираем дубликаты с сохранением порядка
    return list(dict.fromkeys(prices))


def parse_movie_page(movie_url: str) -> dict:
    soup = get_soup(movie_url)

    h1_el = soup.select_one("h1")
    name = h1_el.get_text(" ", strip=True) if h1_el else "Не указано"

    full_text = " ".join(soup.get_text(" ", strip=True).split())

    age_rate = extract_age_rating(full_text)

    venue_match = re.search(r"(SKYLINE(?:\s+Cinema)?(?:\s+в\s+ТРЦ\s+[А-ЯA-ZЁа-яa-z]+)?)", full_text)
    venue_base = venue_match.group(1).strip() if venue_match else "SKYLINE Cinema (Минск)"

    halls = list(dict.fromkeys(re.findall(r"Зал\s*\d+", full_text, flags=re.IGNORECASE)))
    times = list(dict.fromkeys(re.findall(r"\b\d{1,2}:\d{2}\b", full_text)))
    dates = list(
        dict.fromkeys(
            re.findall(
                r"(?:понедельник|вторник|среда|четверг|пятница|суббота|воскресенье),\s*\d{1,2}\s+"
                r"(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)",
                full_text,
                flags=re.IGNORECASE,
            )
        )
    )

    prices = extract_prices(soup, full_text)

    return {
        "name": name,
        "age_rate": age_rate,
        "venue_base": venue_base,
        "halls": halls,
        "dates": dates,
        "times": times,
        "prices": prices,
        "url": movie_url,
    }


def main() -> None:
    movie_urls = collect_movie_links(URL)

    all_prices = []
    events_with_prices = []
    places_count = {}
    parsed_movies = []

    for m_url in movie_urls:
        try:
            info = parse_movie_page(m_url)
        except Exception as exc:
            print(f"Ошибка при обработке {m_url}: {exc}")
            continue

        if info["name"] == "Не указано":
            continue

        parsed_movies.append(info)

        if info["halls"]:
            for hall in info["halls"]:
                place_label = f"{info['venue_base']} - {hall.capitalize()}"
                places_count[place_label] = places_count.get(place_label, 0) + 1
        else:
            places_count[info["venue_base"]] = places_count.get(info["venue_base"], 0) + 1

        for p in info["prices"]:
            all_prices.append(p)
            events_with_prices.append((p, info["name"]))

    with open("afisha.txt", "w", encoding="utf-8") as file:
        for movie in parsed_movies:
            if movie["prices"]:
                if min(movie["prices"]) == max(movie["prices"]):
                    price_str = f"{min(movie['prices']):.2f} руб."
                else:
                    price_str = f"от {min(movie['prices']):.2f} до {max(movie['prices']):.2f} руб."
            else:
                price_str = "Не указана на сайте (цена в виджете покупки)"

            date_str = ", ".join(movie["dates"]) if movie["dates"] else "Дата не указана"
            time_str = ", ".join(movie["times"]) if movie["times"] else "Время не указано"
            halls_str = ", ".join(h.capitalize() for h in movie["halls"]) if movie["halls"] else "Зал не указан"

            lines = [
                f"Название: {movie['name']} ({movie['age_rate']})",
                f"Стоимость билетов: {price_str}",
                f"Место проведения: {movie['venue_base']} ({halls_str})",
                f"Дата и время: {date_str} | {time_str}",
                f"Ссылка: {movie['url']}",
                "",
            ]
            block = "\n".join(lines)
            print(block)
            file.write(block + "\n")

        stats_lines = [
            "Итоговая статистика по разделу (SKYLINE Cinema):",
            f"Всего обработано фильмов: {len(parsed_movies)}",
        ]

        if all_prices:
            min_price = min(all_prices)
            max_price = max(all_prices)
            avg_price = sum(all_prices) / len(all_prices)
            cheapest = min(events_with_prices, key=lambda x: x[0])
            most_expensive = max(events_with_prices, key=lambda x: x[0])

            stats_lines.extend([
                f"Минимальная стоимость билета: {min_price:.2f} руб.",
                f"Максимальная стоимость билета: {max_price:.2f} руб.",
                f"Средняя стоимость билета: {avg_price:.2f} руб.",
                f"Самый дешёвый билет: {cheapest[1]} ({cheapest[0]:.2f} руб.)",
                f"Самый дорогой билет: {most_expensive[1]} ({most_expensive[0]:.2f} руб.)",
            ])
        else:
            stats_lines.append("Стоимость билетов на страницах фильмов skyline.by в HTML не указана.")

        if places_count:
            busiest_place = max(places_count.items(), key=lambda x: x[1])
            stats_lines.append(
                f"Самая загруженная площадка: {busiest_place[0]} (фильмов/сеансов: {busiest_place[1]})"
            )

        stats_block = "\n".join(stats_lines)
        print(stats_block)
        file.write(stats_block + "\n")


if __name__ == "__main__":
    main()