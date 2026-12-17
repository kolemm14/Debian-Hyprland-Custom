// The downloads of Play3r: each one is yt-dlp run as a program (always with an argument list, never through a shell) and a thread that reads what it prints
// (download.h understands the lines). The window asks for a copy of the list to draw it, and takes the files that are done to put them in the queue.
// Included once by player.cpp, inside its anonymous namespace.
#pragma once
#include <sys/wait.h>

#include "download.h"

struct Job {
    enum State { Starting, Downloading, Converting, Done, Failed, Cancelled };
    int id = 0;
    State state = Starting;
    std::string url, dir, title, file, error;
    int format = 0, quality = 1;
    double fraction = 0, speed = 0;
    bool queued = false;  // its file is in the queue already
    pid_t pid = 0;
    bool running() const { return state == Starting || state == Downloading || state == Converting; }
};

// The place of a program in PATH ("" when it is not there).
std::string findInPath(const std::string& name) {
    const char* path = std::getenv("PATH");
    std::string rest = path ? path : "";
    for (size_t p = 0; p <= rest.size();) {
        const size_t q = rest.find(':', p);
        const std::string dir = rest.substr(p, q == std::string::npos ? std::string::npos : q - p);
        const std::string full = (dir.empty() ? "." : dir) + "/" + name;
        if (access(full.c_str(), X_OK) == 0) return full;
        if (q == std::string::npos) break;
        p = q + 1;
    }
    return "";
}

struct Downloader {
    std::mutex mutex;
    std::vector<Job> jobs;
    std::vector<std::thread> threads;
    int nextId = 1, notifyFd = -1;

    void start(int fd) { notifyFd = fd; }
    ~Downloader() {
        {
            std::lock_guard<std::mutex> lock(mutex);
            for (Job& j : jobs) if (j.running() && j.pid > 0) { j.state = Job::Cancelled; kill(j.pid, SIGTERM); }
        }
        for (std::thread& t : threads) if (t.joinable()) t.join();
    }
    void ping() const {
        const char c = 1;
        if (notifyFd >= 0 && write(notifyFd, &c, 1) < 0) {}
    }

    int add(const std::string& url, const std::string& dir, int format, int quality) {
        int id;
        {
            std::lock_guard<std::mutex> lock(mutex);
            Job j;
            j.id = id = nextId++;
            j.url = url;
            j.dir = dir;
            j.format = format;
            j.quality = quality;
            j.title = url;
            jobs.push_back(j);
        }
        threads.emplace_back([this, id] { run(id); });
        return id;
    }
    void cancel(int id) {
        std::lock_guard<std::mutex> lock(mutex);
        for (Job& j : jobs) if (j.id == id && j.running()) { j.state = Job::Cancelled; if (j.pid > 0) kill(j.pid, SIGTERM); }
    }
    // A job that failed or was stopped starts again (what it had downloaded is kept by yt-dlp).
    void retry(int id) {
        {
            std::lock_guard<std::mutex> lock(mutex);
            bool found = false;
            for (Job& j : jobs) if (j.id == id && (j.state == Job::Failed || j.state == Job::Cancelled)) { j = Job{id, Job::Starting, j.url, j.dir, j.url, "", "", j.format, j.quality}; found = true; }
            if (!found) return;
        }
        threads.emplace_back([this, id] { run(id); });
        ping();
    }
    // The ones that are not running any more leave the list.
    void clearFinished() {
        std::lock_guard<std::mutex> lock(mutex);
        jobs.erase(std::remove_if(jobs.begin(), jobs.end(), [](const Job& j) { return !j.running(); }), jobs.end());
    }
    std::vector<Job> snapshot() {
        std::lock_guard<std::mutex> lock(mutex);
        return jobs;
    }
    // The files that finished since the last call (each one once): they are for the queue.
    std::vector<std::string> takeFinished() {
        std::vector<std::string> files;
        std::lock_guard<std::mutex> lock(mutex);
        for (Job& j : jobs) if (j.state == Job::Done && !j.queued) { j.queued = true; files.push_back(j.file); }
        return files;
    }
    bool anyRunning() {
        std::lock_guard<std::mutex> lock(mutex);
        for (const Job& j : jobs) if (j.running()) return true;
        return false;
    }

    // Under the lock: the job with this id (null when it is gone).
    Job* find(int id) {
        for (Job& j : jobs) if (j.id == id) return &j;
        return nullptr;
    }
    void finish(int id, Job::State state, const std::string& error) {
        std::lock_guard<std::mutex> lock(mutex);
        if (Job* j = find(id)) {
            j->pid = 0;
            if (j->state != Job::Cancelled) { j->state = state; j->error = error; }
        }
        ping();
    }
    void apply(int id, const download::Line& line) {
        std::lock_guard<std::mutex> lock(mutex);
        Job* j = find(id);
        if (!j || j->state == Job::Cancelled) return;
        switch (line.kind) {
            case download::Line::Title: j->title = line.text; break;
            case download::Line::Progress:
                j->state = line.fraction >= 1 ? Job::Converting : Job::Downloading;
                j->fraction = line.fraction;
                j->speed = line.speed;
                break;
            case download::Line::Done: j->file = line.text; break;
            case download::Line::Error: j->error = line.text; break;
            default: return;
        }
        ping();
    }

    void run(int id) {
        std::vector<std::string> argv;
        std::string dir;
        {
            std::lock_guard<std::mutex> lock(mutex);
            Job* j = find(id);
            if (!j) return;
            dir = j->dir;
            argv = download::arguments(j->url, j->dir, j->format, j->quality);
        }
        std::error_code ec;
        std::filesystem::create_directories(dir, ec);
        int out[2];
        if (pipe(out) != 0) { finish(id, Job::Failed, "pipe"); return; }
        std::vector<char*> args;
        for (const std::string& a : argv) args.push_back(const_cast<char*>(a.c_str()));
        args.push_back(nullptr);
        const pid_t pid = fork();
        if (pid < 0) { close(out[0]); close(out[1]); finish(id, Job::Failed, "fork"); return; }
        if (pid == 0) {
            dup2(out[1], 1);
            dup2(out[1], 2);
            const int null = open("/dev/null", O_RDONLY);
            if (null >= 0) dup2(null, 0);
            close(out[0]);
            close(out[1]);
            execvp(args[0], args.data());
            _exit(127);
        }
        close(out[1]);
        {
            std::lock_guard<std::mutex> lock(mutex);
            if (Job* j = find(id)) { j->pid = pid; if (j->state == Job::Cancelled) kill(pid, SIGTERM); }
        }
        std::string pending;
        char buf[4096];
        ssize_t n;
        while ((n = read(out[0], buf, sizeof buf)) > 0) {
            pending.append(buf, static_cast<size_t>(n));
            for (size_t nl; (nl = pending.find('\n')) != std::string::npos;) {
                apply(id, download::parseLine(pending.substr(0, nl)));
                pending.erase(0, nl + 1);
            }
        }
        if (!pending.empty()) apply(id, download::parseLine(pending));
        close(out[0]);
        int status = 0;
        waitpid(pid, &status, 0);
        std::string error, file;
        {
            std::lock_guard<std::mutex> lock(mutex);
            if (Job* j = find(id)) { error = j->error; file = j->file; }
        }
        const bool exited = WIFEXITED(status);
        if (exited && WEXITSTATUS(status) == 127) finish(id, Job::Failed, "missing");
        else if (exited && WEXITSTATUS(status) == 0 && !file.empty() && std::filesystem::is_regular_file(file, ec)) finish(id, Job::Done, "");
        else finish(id, Job::Failed, error);
    }
} g_downloads;
