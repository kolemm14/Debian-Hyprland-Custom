// The editing of the queue of Play3r: moving and removing songs keep the playing one and the history pointing at the right songs, and the favorites toggle.
#include "../../src/player/queueedit.h"

#include <cstdio>
#include <string>
#include <vector>

static int failures = 0;
#define CHECK(cond, ...) do { if (!(cond)) { failures++; std::printf("  FAIL: "); std::printf(__VA_ARGS__); std::printf("\n"); } } while (0)

// Moves the song at `from` to `to` in a list of letters and checks that every position follows its song.
static void checkMove(int from, int to) {
    std::vector<char> songs{'a', 'b', 'c', 'd', 'e'};
    const std::vector<char> before = songs;
    queueedit::moveItem(songs, from, to);
    for (int i = 0; i < 5; i++) CHECK(songs[static_cast<size_t>(queueedit::afterMove(i, from, to))] == before[static_cast<size_t>(i)], "move %d->%d: the song at %d is lost", from, to, i);
}

int main() {
    std::printf("move\n");
    for (int from = 0; from < 5; from++)
        for (int to = 0; to < 5; to++) checkMove(from, to);
    std::vector<char> v{'a', 'b', 'c', 'd'};
    queueedit::moveItem(v, 0, 2);
    CHECK((v == std::vector<char>{'b', 'c', 'a', 'd'}), "a forward move");
    queueedit::moveItem(v, 3, 1);
    CHECK((v == std::vector<char>{'b', 'd', 'c', 'a'}), "a backward move");
    queueedit::moveItem(v, 1, 9);
    queueedit::moveItem(v, -1, 2);
    CHECK((v == std::vector<char>{'b', 'd', 'c', 'a'}), "a move outside the list changes nothing");

    std::printf("erase\n");
    CHECK(queueedit::afterErase(1, 1) == -1, "the removed song has no position");
    CHECK(queueedit::afterErase(0, 2) == 0, "a song before the removed one stays");
    CHECK(queueedit::afterErase(4, 2) == 3, "a song after the removed one moves up");
    std::vector<int> played{0, 2, 4, 2};
    queueedit::remapErase(played, 2);
    CHECK((played == std::vector<int>{0, 3}), "the history forgets the removed song and follows the others (%zu left)", played.size());
    std::vector<int> moved{0, 1, 2, 3};
    queueedit::remapMove(moved, 0, 2);
    CHECK((moved == std::vector<int>{2, 0, 1, 3}), "the history follows a move");

    std::printf("favorites\n");
    std::vector<std::string> fav;
    CHECK(!queueedit::isFavorite(fav, "/m/a.mp3"), "nothing is a favorite at first");
    CHECK(queueedit::toggleFavorite(fav, "/m/a.mp3"), "it becomes a favorite");
    CHECK(queueedit::toggleFavorite(fav, "/m/b.mp3"), "another one too");
    CHECK(queueedit::isFavorite(fav, "/m/a.mp3") && fav.size() == 2, "both are there");
    CHECK(!queueedit::toggleFavorite(fav, "/m/a.mp3"), "toggling again takes it out");
    CHECK(!queueedit::isFavorite(fav, "/m/a.mp3") && fav.size() == 1, "only the other one is left");

    if (failures) { std::printf("%d failures\n", failures); return 1; }
    std::printf("ok\n");
    return 0;
}
