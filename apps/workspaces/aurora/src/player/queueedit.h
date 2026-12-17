// Editing the queue of Play3r: where a position ends up when a song is moved or removed, and the list of favorites. No window and no audio here, so the
// tests (tests/player/test_queue.cpp) can run it alone.
#pragma once
#include <algorithm>
#include <string>
#include <vector>

namespace queueedit {

// Where the song that was at `i` is after the one at `from` was moved to `to`.
inline int afterMove(int i, int from, int to) {
    if (i == from) return to;
    if (from < to && i > from && i <= to) return i - 1;
    if (from > to && i >= to && i < from) return i + 1;
    return i;
}

// Where the song that was at `i` is after the one at `at` was removed (-1: it is the one that was removed).
inline int afterErase(int i, int at) {
    if (i == at) return -1;
    return i > at ? i - 1 : i;
}

template <class T>
void moveItem(std::vector<T>& items, int from, int to) {
    const int n = static_cast<int>(items.size());
    if (from < 0 || from >= n || to < 0 || to >= n || from == to) return;
    if (from < to) std::rotate(items.begin() + from, items.begin() + from + 1, items.begin() + to + 1);
    else std::rotate(items.begin() + to, items.begin() + from, items.begin() + from + 1);
}

// The positions of a list (the songs played before) after a move or a removal; what was removed leaves the list.
inline void remapMove(std::vector<int>& positions, int from, int to) {
    for (int& p : positions) p = afterMove(p, from, to);
}
inline void remapErase(std::vector<int>& positions, int at) {
    for (int& p : positions) p = afterErase(p, at);
    positions.erase(std::remove(positions.begin(), positions.end(), -1), positions.end());
}

inline bool isFavorite(const std::vector<std::string>& favorites, const std::string& path) {
    return std::find(favorites.begin(), favorites.end(), path) != favorites.end();
}
// Adds the song to the favorites, or takes it out when it is there. True when it is a favorite now.
inline bool toggleFavorite(std::vector<std::string>& favorites, const std::string& path) {
    const auto it = std::find(favorites.begin(), favorites.end(), path);
    if (it != favorites.end()) { favorites.erase(it); return false; }
    favorites.push_back(path);
    return true;
}

}  // namespace queueedit
