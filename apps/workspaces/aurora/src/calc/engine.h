// Calculat3: the maths. No window and no drawing in here (so it can be tested alone): a parser and an evaluator for what is typed in the calculator,
// and the way a number is written back. Numbers are complex long doubles; the programming operations work on integers of the chosen word size.
#pragma once
#include <algorithm>
#include <cctype>
#include <cmath>
#include <complex>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <string>
#include <vector>

namespace calc {

using Num = std::complex<long double>;
enum class Angle { Deg, Rad, Grad };
enum class Err { None, Syntax, DivZero, Domain, Overflow, Unknown, Args, NeedInt, Depth, Reserved };

struct UserFn { std::vector<std::string> params; std::string body; };

struct Env {
    std::map<std::string, Num> vars;
    std::map<std::string, UserFn> fns;
    Num ans{0, 0};
    Angle angle = Angle::Deg;
    int wordBits = 64;  // 8, 16, 32 or 64
};

struct Result {
    Err err = Err::None;
    Num value{0, 0};
    std::string detail;    // the name that is not known
    std::string assigned;  // the variable or function that was defined, if the text was a definition
    bool ok() const { return err == Err::None; }
};

struct FnInfo { const char* name; int minArgs, maxArgs; };
inline const std::vector<FnInfo>& builtins() {
    static const std::vector<FnInfo> v = {
        {"sin", 1, 1}, {"cos", 1, 1}, {"tan", 1, 1}, {"sec", 1, 1}, {"csc", 1, 1}, {"cot", 1, 1},
        {"asin", 1, 1}, {"acos", 1, 1}, {"atan", 1, 1}, {"atan2", 2, 2},
        {"sinh", 1, 1}, {"cosh", 1, 1}, {"tanh", 1, 1}, {"asinh", 1, 1}, {"acosh", 1, 1}, {"atanh", 1, 1},
        {"exp", 1, 1}, {"ln", 1, 1}, {"log", 1, 2}, {"log2", 1, 1}, {"sqrt", 1, 1}, {"cbrt", 1, 1}, {"root", 2, 2}, {"pow", 2, 2}, {"hypot", 2, 2},
        {"abs", 1, 1}, {"arg", 1, 1}, {"conj", 1, 1}, {"re", 1, 1}, {"im", 1, 1},
        {"floor", 1, 1}, {"ceil", 1, 1}, {"round", 1, 1}, {"trunc", 1, 1}, {"int", 1, 1}, {"frac", 1, 1}, {"sgn", 1, 1},
        {"fact", 1, 1}, {"gamma", 1, 1}, {"ncr", 2, 2}, {"npr", 2, 2}, {"gcd", 2, 2}, {"lcm", 2, 2}, {"mod", 2, 2}, {"modexp", 3, 3},
        {"min", 1, 64}, {"max", 1, 64}, {"sum", 1, 64}, {"avg", 1, 64}, {"prod", 1, 64},
        {"rand", 0, 0}, {"radians", 1, 1}, {"degrees", 1, 1}, {"ones", 1, 1}, {"twos", 1, 1},
    };
    return v;
}

namespace detail {
constexpr long double kPi = 3.14159265358979323846264338327950288L;
struct Fail { Err err; std::string detail; };
[[noreturn]] inline void fail(Err e, std::string d = "") { throw Fail{e, std::move(d)}; }

inline std::string lower(std::string s) { for (char& c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c))); return s; }
inline bool isIdStart(unsigned char c) { return std::isalpha(c) || c == '_' ; }
inline bool isIdChar(unsigned char c) { return std::isalnum(c) || c == '_'; }

// Rounds away the noise of a calculation (e^(i pi) is -1, not -1 + 1.2e-19 i).
inline Num clean(Num z) {
    z = {z.real() + 0.0L, z.imag() + 0.0L};  // (no negative zero: it would pick the wrong side of a branch cut)
    const long double m = std::abs(z);
    if (m == 0) return z;
    if (std::fabs(z.imag()) < m * 1e-17L) z = {z.real(), 0};
    if (std::fabs(z.real()) < m * 1e-17L) z = {0, z.imag()};
    return z;
}
inline bool isReal(const Num& z) { return z.imag() == 0; }
inline void needReal(const Num& z) { if (!isReal(z)) fail(Err::Domain); }
inline void finite(const Num& z) { if (!std::isfinite(z.real()) || !std::isfinite(z.imag())) fail(Err::Overflow); }
inline bool isInteger(long double x) { return std::isfinite(x) && std::fabs(x - std::nearbyintl(x)) <= 1e-9L * std::max(1.0L, std::fabs(x)); }

inline long double toRad(const Env& e, long double x) {
    return e.angle == Angle::Deg ? x * kPi / 180 : e.angle == Angle::Grad ? x * kPi / 200 : x;
}
inline long double fromRad(const Env& e, long double x) {
    return e.angle == Angle::Deg ? x * 180 / kPi : e.angle == Angle::Grad ? x * 200 / kPi : x;
}

// sin and cos of a real angle: exact on the multiples of a right angle, in degrees and gradians too.
inline long double sinCos(const Env& e, long double a, bool cosine) {
    if (e.angle != Angle::Rad) {
        const long double turn = e.angle == Angle::Deg ? 360 : 400, quarter = turn / 4;
        const long double r = std::fmodl(a, turn);
        const long double q = r / quarter;
        if (isInteger(q) && std::fabs(q - std::nearbyintl(q)) < 1e-12L) {
            const int k = static_cast<int>(std::lround(q)) & 3;  // 0 1 2 3 right angles
            static const int s[4] = {0, 1, 0, -1}, c[4] = {1, 0, -1, 0};
            return cosine ? c[k] : s[k];
        }
    }
    const long double v = cosine ? std::cosl(toRad(e, a)) : std::sinl(toRad(e, a));
    return std::fabs(v) < 1e-18L ? 0 : v;
}

inline Num powNum(const Num& a, const Num& b) {
    if (a == Num(0, 0)) {
        if (b == Num(0, 0)) return {1, 0};
        if (isReal(b) && b.real() < 0) fail(Err::DivZero);
        return {0, 0};
    }
    if (isReal(a) && isReal(b)) {
        if (a.real() > 0 || isInteger(b.real())) return {powl(a.real(), isInteger(b.real()) ? std::nearbyintl(b.real()) : b.real()), 0};
    }
    return std::pow(a, b);
}

inline long double gammaOf(long double x) {
    if (x <= 0 && isInteger(x)) fail(Err::Domain);
    return tgammal(x);
}

// An integer for the programming operations: a real number with no fraction, in two's complement of the word size.
inline uint64_t wordMask(int bits) { return bits >= 64 ? ~0ULL : ((1ULL << bits) - 1); }
inline uint64_t toWord(const Env& e, const Num& z) {
    needReal(z);
    if (!isInteger(z.real())) fail(Err::NeedInt);
    const long double r = std::nearbyintl(z.real());
    if (std::fabs(r) >= 1.8446744073709551616e19L) fail(Err::Overflow);
    const uint64_t u = r < 0 ? static_cast<uint64_t>(-static_cast<__int128>(r)) : static_cast<uint64_t>(r);
    return (r < 0 ? (~u + 1) : u) & wordMask(e.wordBits);
}
inline Num fromWord(uint64_t u) { return {static_cast<long double>(u), 0}; }

inline long double need(const Num& z) { needReal(z); return z.real(); }
inline long double needInt(const Num& z) { needReal(z); if (!isInteger(z.real())) fail(Err::NeedInt); return std::nearbyintl(z.real()); }

inline Num factorialOf(const Num& z) {
    needReal(z);
    const long double x = z.real();
    if (isInteger(x)) {
        if (x < 0) fail(Err::Domain);
        if (x > 1754) fail(Err::Overflow);
        long double r = 1;
        for (int i = 2; i <= static_cast<int>(std::nearbyintl(x)); i++) r *= i;
        return {r, 0};
    }
    if (x < -1) fail(Err::Domain);
    return {gammaOf(x + 1), 0};
}

inline Num call(const std::string& name, const std::vector<Num>& a, Env& env) {
    auto r = [&](long double v) { return Num(v, 0); };
    const Num& x = a.empty() ? Num(0, 0) : a[0];
    const bool real = isReal(x);
    if (name == "sin") return real ? r(sinCos(env, x.real(), false)) : std::sin(x);
    if (name == "cos") return real ? r(sinCos(env, x.real(), true)) : std::cos(x);
    if (name == "tan" || name == "sec" || name == "csc" || name == "cot") {
        if (!real) {
            if (name == "tan") return std::tan(x);
            if (name == "sec") return Num(1, 0) / std::cos(x);
            if (name == "csc") return Num(1, 0) / std::sin(x);
            return std::cos(x) / std::sin(x);
        }
        const long double s = sinCos(env, x.real(), false), c = sinCos(env, x.real(), true);
        if (name == "tan") { if (c == 0) fail(Err::Domain); return r(s / c); }
        if (name == "sec") { if (c == 0) fail(Err::Domain); return r(1 / c); }
        if (name == "csc") { if (s == 0) fail(Err::Domain); return r(1 / s); }
        if (s == 0) fail(Err::Domain);
        return r(c / s);
    }
    if (name == "asin" || name == "acos" || name == "atan") {
        Num v = name == "asin" ? std::asin(x) : name == "acos" ? std::acos(x) : std::atan(x);
        if (isReal(x) && std::fabs(v.imag()) < 1e-30L && (name == "atan" || std::fabs(x.real()) <= 1)) v = {fromRad(env, v.real()), 0};
        return v;
    }
    if (name == "atan2") return r(fromRad(env, atan2l(need(x), need(a[1]))));
    if (name == "sinh") return std::sinh(x);
    if (name == "cosh") return std::cosh(x);
    if (name == "tanh") return std::tanh(x);
    if (name == "asinh") return std::asinh(x);
    if (name == "acosh") return std::acosh(x);
    if (name == "atanh") { if (real && std::fabs(x.real()) == 1) fail(Err::DivZero); return std::atanh(x); }
    if (name == "exp") return std::exp(x);
    if (name == "ln" || name == "log" || name == "log2") {
        if (x == Num(0, 0)) fail(Err::Domain);
        const long double base = name == "ln" ? 0 : name == "log2" ? 2 : 10;
        if (name == "log" && a.size() == 2) {
            if (a[1] == Num(0, 0) || a[1] == Num(1, 0)) fail(Err::Domain);
            return std::log(x) / std::log(a[1]);
        }
        if (name == "ln") return std::log(x);
        if (real && x.real() > 0) return r(name == "log2" ? log2l(x.real()) : log10l(x.real()));
        return std::log(x) / std::log(Num(base, 0));
    }
    if (name == "sqrt") return real ? (x.real() >= 0 ? r(sqrtl(x.real())) : Num(0, sqrtl(-x.real()))) : std::sqrt(x);
    if (name == "cbrt") return real ? r(cbrtl(x.real())) : powNum(x, r(1.0L / 3));
    if (name == "root") {
        const Num& n = a[1];
        if (n == Num(0, 0)) fail(Err::DivZero);
        if (real && isReal(n) && x.real() < 0 && isInteger(n.real()) && (static_cast<long long>(std::nearbyintl(n.real())) & 1)) return r(-powl(-x.real(), 1 / n.real()));
        return powNum(x, Num(1, 0) / n);
    }
    if (name == "pow") return powNum(x, a[1]);
    if (name == "hypot") return r(hypotl(need(x), need(a[1])));
    if (name == "abs") return r(std::abs(x));
    if (name == "arg") { if (x == Num(0, 0)) fail(Err::Domain); return r(fromRad(env, std::arg(x))); }
    if (name == "conj") return std::conj(x);
    if (name == "re") return r(x.real());
    if (name == "im") return r(x.imag());
    if (name == "floor") return r(floorl(need(x)));
    if (name == "ceil") return r(ceill(need(x)));
    if (name == "round") return r(roundl(need(x)));
    if (name == "trunc" || name == "int") return r(truncl(need(x)));
    if (name == "frac") { const long double v = need(x); return r(v - truncl(v)); }
    if (name == "sgn") { if (real) return r(x.real() > 0 ? 1 : x.real() < 0 ? -1 : 0); return x / std::abs(x); }
    if (name == "fact") return factorialOf(x);
    if (name == "gamma") return r(gammaOf(need(x)));
    if (name == "ncr" || name == "npr") {
        const long double n = needInt(x), k = needInt(a[1]);
        if (n < 0 || k < 0 || k > n) fail(Err::Domain);
        long double out = 1;
        const bool perm = name == "npr";
        for (long double i = 1; i <= k; i++) { out = perm ? out * (n - k + i) : out * (n - k + i) / i; if (!std::isfinite(out)) fail(Err::Overflow); }
        return r(perm ? out : std::nearbyintl(out));
    }
    if (name == "gcd" || name == "lcm") {
        long double p = std::fabs(needInt(x)), q = std::fabs(needInt(a[1])), gg = p, hh = q;
        while (hh != 0) { const long double t = fmodl(gg, hh); gg = hh; hh = t; }
        if (name == "gcd") return r(gg);
        return r(gg == 0 ? 0 : p / gg * q);
    }
    if (name == "mod") {
        const long double b = need(a[1]), v = need(x);
        if (b == 0) fail(Err::DivZero);
        return r(v - b * floorl(v / b));
    }
    if (name == "modexp") {
        const long double m = std::fabs(needInt(a[2]));
        long double b = needInt(x), e = needInt(a[1]);
        if (m == 0) fail(Err::DivZero);
        if (e < 0) fail(Err::Domain);
        if (m >= 4294967296.0L) fail(Err::Overflow);
        unsigned __int128 res = 1, base = static_cast<unsigned __int128>(static_cast<long long>(fmodl(fmodl(b, m) + m, m))), mm = static_cast<unsigned __int128>(m);
        unsigned long long ee = static_cast<unsigned long long>(e);
        while (ee) { if (ee & 1) res = res * base % mm; base = base * base % mm; ee >>= 1; }
        return r(static_cast<long double>(res % mm));
    }
    if (name == "min" || name == "max" || name == "sum" || name == "avg" || name == "prod") {
        long double acc = name == "prod" ? 1 : 0, lo = need(a[0]), hi = lo;
        for (const Num& v : a) {
            const long double t = need(v);
            lo = std::min(lo, t); hi = std::max(hi, t);
            acc = name == "prod" ? acc * t : acc + t;
        }
        return r(name == "min" ? lo : name == "max" ? hi : name == "avg" ? acc / static_cast<long double>(a.size()) : acc);
    }
    if (name == "rand") return r(static_cast<long double>(std::rand()) / (static_cast<long double>(RAND_MAX) + 1));
    if (name == "radians") return r(need(x) * kPi / 180);
    if (name == "degrees") return r(need(x) * 180 / kPi);
    if (name == "ones") return fromWord((~toWord(env, x)) & wordMask(env.wordBits));
    if (name == "twos") { const uint64_t w = toWord(env, x); return fromWord(((~w) + 1) & wordMask(env.wordBits)); }
    fail(Err::Unknown, name);
}

struct Parser {
    const std::string& s;
    Env& env;
    const std::map<std::string, Num>* locals = nullptr;
    int depth = 0;
    size_t p = 0;
    bool percentTerm = false;  // the last term was a bare "n%"

    Parser(const std::string& text, Env& e, int d = 0) : s(text), env(e), depth(d) {}

    void ws() {
        while (p < s.size()) {
            if (s[p] == ' ' || s[p] == '\t' || s[p] == '\n') p++;
            else if (s.compare(p, 3, "\xE2\x80\x89") == 0 || s.compare(p, 3, "\xE2\x80\xAF") == 0) p += 3;  // thin spaces
            else break;
        }
    }
    bool eat(const char* tok) {
        ws();
        const size_t n = std::char_traits<char>::length(tok);
        if (s.compare(p, n, tok) == 0) { p += n; return true; }
        return false;
    }
    bool peek(const char* tok) { ws(); return s.compare(p, std::char_traits<char>::length(tok), tok) == 0; }
    bool peekWord(const char* w) {
        ws();
        const size_t n = std::char_traits<char>::length(w);
        return s.compare(p, n, w) == 0 && (p + n >= s.size() || !isIdChar(static_cast<unsigned char>(s[p + n])));
    }
    bool eatWord(const char* w) { if (!peekWord(w)) return false; p += std::char_traits<char>::length(w); return true; }
    bool atEnd() { ws(); return p >= s.size(); }

    // ---- what a name can be ----
    bool lookupVar(const std::string& name, Num& out) const {
        if (locals) { auto it = locals->find(name); if (it != locals->end()) { out = it->second; return true; } }
        auto it = env.vars.find(name);
        if (it != env.vars.end()) { out = it->second; return true; }
        return false;
    }
    static bool constant(const std::string& lname, Num& out) {
        if (lname == "pi") out = {kPi, 0};
        else if (lname == "e") out = {2.71828182845904523536028747135266250L, 0};
        else if (lname == "i") out = {0, 1};
        else if (lname == "phi") out = {1.61803398874989484820458683436563812L, 0};
        else if (lname == "tau") out = {2 * kPi, 0};
        else return false;
        return true;
    }
    static const FnInfo* builtin(const std::string& lname) {
        for (const FnInfo& f : builtins()) if (lname == f.name) return &f;
        return nullptr;
    }
    static std::string canonical(const std::string& lname) {
        static const std::map<std::string, std::string> alias = {{"arcsin", "asin"}, {"arccos", "acos"}, {"arctan", "atan"}, {"arsinh", "asinh"}, {"arcosh", "acosh"}, {"artanh", "atanh"},
                                                                 {"ctg", "cot"}, {"tg", "tan"}, {"lg", "log"}, {"factorial", "fact"}, {"signum", "sgn"}, {"sign", "sgn"}, {"mean", "avg"},
                                                                 {"average", "avg"}, {"ncr", "ncr"}, {"npr", "npr"}, {"random", "rand"}, {"exp", "exp"}, {"cuberoot", "cbrt"}, {"mod", "mod"}};
        auto it = alias.find(lname);
        return it == alias.end() ? lname : it->second;
    }

    // The longest name that starts at `at` and that the calculator knows ("2pi", "xy", "sinx").
    struct Known { size_t len = 0; int kind = 0; std::string name; };  // kind: 1 function, 2 user function, 3 variable, 4 constant
    Known knownAt(size_t at) const {
        Known best;
        size_t end = at;
        while (end < s.size() && isIdChar(static_cast<unsigned char>(s[end]))) end++;
        for (size_t len = end - at; len >= 1; len--) {
            const std::string word = s.substr(at, len), lw = canonical(lower(word));
            Num tmp;
            if (locals && locals->count(word)) { best = {len, 3, word}; break; }
            if (env.fns.count(word)) { best = {len, 2, word}; break; }
            if (env.vars.count(word)) { best = {len, 3, word}; break; }
            if (builtin(lw)) { best = {len, 1, lw}; break; }
            if (lw == "ans" || constant(lw, tmp)) { best = {len, 4, lw}; break; }
        }
        return best;
    }

    // ---- the grammar, from the loosest operator to the tightest ----
    Num parseOr() {
        Num v = parseXor();
        for (;;) {
            if (eatWord("or") || eat("|")) v = fromWord(toWord(env, v) | toWord(env, parseXor()));
            else if (eatWord("nor")) v = fromWord(~(toWord(env, v) | toWord(env, parseXor())) & wordMask(env.wordBits));
            else return v;
        }
    }
    Num parseXor() {
        Num v = parseAnd();
        for (;;) {
            if (eatWord("xor")) v = fromWord(toWord(env, v) ^ toWord(env, parseAnd()));
            else if (eatWord("xnor") || eatWord("nxor")) v = fromWord(~(toWord(env, v) ^ toWord(env, parseAnd())) & wordMask(env.wordBits));
            else return v;
        }
    }
    Num parseAnd() {
        Num v = parseShift();
        for (;;) {
            if (eatWord("and") || eat("&")) v = fromWord(toWord(env, v) & toWord(env, parseShift()));
            else if (eatWord("nand")) v = fromWord(~(toWord(env, v) & toWord(env, parseShift())) & wordMask(env.wordBits));
            else return v;
        }
    }
    Num parseShift() {
        Num v = parseAdd();
        for (;;) {
            const bool left = peek("<<"), right = peek(">>");
            if (!left && !right) return v;
            p += 2;
            const Num n = parseAdd();
            const long double k = needInt(n);
            const uint64_t w = toWord(env, v);
            if (k < 0 || k >= 64) { v = fromWord(0); continue; }
            v = fromWord((left ? (w << static_cast<int>(k)) : (w >> static_cast<int>(k))) & wordMask(env.wordBits));
        }
    }
    Num parseAdd() {
        Num v = parseMul();
        for (;;) {
            const bool plus = eat("+"), minus = !plus && (eat("-") || eat("\xE2\x88\x92"));
            if (!plus && !minus) return v;
            Num rhs = parseMul();
            if (percentTerm) rhs = v * rhs;  // "100 + 10%" is 100 + 10% of 100
            percentTerm = false;
            v = plus ? v + rhs : v - rhs;
            finite(v);
        }
    }
    bool startsPrimary() {
        ws();
        if (p >= s.size()) return false;
        const unsigned char c = static_cast<unsigned char>(s[p]);
        if (std::isdigit(c) || c == '.' || c == '(') return true;
        if (c >= 0x80) return peek("\xCF\x80") || peek("\xCF\x86") || peek("\xCF\x84") || peek("\xE2\x88\x9A");  // pi phi tau sqrt
        if (isIdStart(c)) {
            for (const char* w : {"mod", "and", "or", "xor", "nand", "nor", "xnor", "nxor"}) if (peekWord(w)) return false;
            return true;
        }
        return false;
    }
    Num parseMul() {
        percentTerm = false;
        Num v = parseUnary();
        for (;;) {
            if (eat("*") || eat("\xC3\x97") || eat("\xC2\xB7")) { const Num r = parseUnary(); v *= r; percentTerm = false; }
            else if (eat("/") || eat("\xC3\xB7")) {
                const Num r = parseUnary();
                if (r == Num(0, 0)) fail(Err::DivZero);
                v /= r;
                percentTerm = false;
            } else if (eatWord("mod")) { const Num r = parseUnary(); v = call("mod", {v, r}, env); percentTerm = false; }
            else if (startsPrimary()) { const Num r = parseUnary(); v *= r; percentTerm = false; }  // 2pi, 3(4+1), 2x
            else return v;
            finite(v);
        }
    }
    Num parseUnary() {
        if (eat("-") || eat("\xE2\x88\x92")) return clean(-parseUnary());
        if (eat("+")) return parseUnary();
        if (eat("~") || eatWord("not")) return fromWord(~toWord(env, parseUnary()) & wordMask(env.wordBits));
        return parsePower();
    }
    Num parsePower() {
        Num base = parsePostfix();
        if (eat("^") || eat("**")) {
            percentTerm = false;
            // the exponent: a sign, then the next power (a^b^c is a^(b^c))
            Num ex;
            if (eat("-") || eat("\xE2\x88\x92")) ex = -parsePowerOperand();
            else { eat("+"); ex = parsePowerOperand(); }
            base = powNum(base, ex);
            finite(base);
        }
        return base;
    }
    Num parsePowerOperand() { return parsePower(); }


    // A power written with superscript digits (², ⁻⁶): the number it stands for, or 0 when none starts here.
    static int superscriptDigit(const std::string& str, size_t at, size_t& len) {
        static const char* d[10] = {"\xE2\x81\xB0", "\xC2\xB9", "\xC2\xB2", "\xC2\xB3", "\xE2\x81\xB4", "\xE2\x81\xB5", "\xE2\x81\xB6", "\xE2\x81\xB7", "\xE2\x81\xB8", "\xE2\x81\xB9"};
        for (int i = 0; i < 10; i++) {
            const size_t n = std::char_traits<char>::length(d[i]);
            if (str.compare(at, n, d[i]) == 0) { len = n; return i; }
        }
        return -1;
    }
    bool superscriptAhead() {
        ws();
        size_t len = 0, at = p;
        if (s.compare(at, 3, "\xE2\x81\xBB") == 0) at += 3;
        return superscriptDigit(s, at, len) >= 0;
    }
    Num parseSuperscript() {
        ws();
        bool neg = false;
        if (s.compare(p, 3, "\xE2\x81\xBB") == 0) { neg = true; p += 3; }
        long double n = 0;
        size_t len = 0;
        for (int d = superscriptDigit(s, p, len); d >= 0; d = superscriptDigit(s, p, len)) { n = n * 10 + d; p += len; }
        return {neg ? -n : n, 0};
    }

    Num parsePostfix() {
        Num v = parsePrimary();
        for (;;) {
            if (peek("!") && !peek("!=")) { p++; v = factorialOf(v); percentTerm = false; }
            else if (eat("%")) { v /= 100; percentTerm = true; }
            else if (eat("\xC2\xB0")) {  // the degree sign: 30° is 30 degrees, in the unit in use
                if (env.angle == Angle::Rad) v *= kPi / 180;
                else if (env.angle == Angle::Grad) v *= 200.0L / 180;
                percentTerm = false;
            }
            else if (superscriptAhead()) { v = powNum(v, parseSuperscript()); percentTerm = false; }  // x², 10⁻⁶
            else return v;
            finite(v);
        }
    }

    Num parseNumber() {
        ws();
        const size_t start = p;
        if (s[p] == '0' && p + 1 < s.size() && (s[p + 1] == 'x' || s[p + 1] == 'X' || s[p + 1] == 'b' || s[p + 1] == 'B' || s[p + 1] == 'o' || s[p + 1] == 'O')) {
            const int base = (s[p + 1] == 'x' || s[p + 1] == 'X') ? 16 : (s[p + 1] == 'b' || s[p + 1] == 'B') ? 2 : 8;
            size_t q = p + 2;
            long double v = 0;
            int digits = 0;
            while (q < s.size()) {
                const int d = std::isdigit(static_cast<unsigned char>(s[q])) ? s[q] - '0' : std::isxdigit(static_cast<unsigned char>(s[q])) && base == 16 ? std::tolower(static_cast<unsigned char>(s[q])) - 'a' + 10 : 99;
                if (d >= base) break;
                v = v * base + d;
                digits++;
                q++;
            }
            if (digits == 0) fail(Err::Syntax);
            p = q;
            return {v, 0};
        }
        std::string digits;
        bool dot = false;
        while (p < s.size()) {
            const char c = s[p];
            if (std::isdigit(static_cast<unsigned char>(c))) { digits += c; p++; }
            else if (c == '.' && !dot) { dot = true; digits += c; p++; }
            else if (s.compare(p, 3, "\xE2\x80\x89") == 0 || s.compare(p, 3, "\xE2\x80\xAF") == 0) {  // a thin space between digits (the separator the display writes)
                if (p + 3 < s.size() && std::isdigit(static_cast<unsigned char>(s[p + 3])) && !dot) p += 3;
                else break;
            } else break;
        }
        if (digits.empty() || digits == ".") { p = start; fail(Err::Syntax); }
        if (p < s.size() && (s[p] == 'e' || s[p] == 'E')) {
            size_t q = p + 1;
            if (q < s.size() && (s[q] == '+' || s[q] == '-')) q++;
            if (q < s.size() && std::isdigit(static_cast<unsigned char>(s[q]))) {
                while (q < s.size() && std::isdigit(static_cast<unsigned char>(s[q]))) q++;
                digits += s.substr(p, q - p);
                p = q;
            }
        }
        return {strtold(digits.c_str(), nullptr), 0};
    }

    std::vector<Num> parseArgs() {
        std::vector<Num> out;
        if (!eat("(")) fail(Err::Syntax);
        if (eat(")")) return out;
        do { out.push_back(parseOr()); } while (eat(",") || eat(";"));
        if (!eat(")")) fail(Err::Syntax);
        return out;
    }

    Num applyBuiltin(const std::string& name) {
        const FnInfo* info = builtin(name);
        std::vector<Num> args;
        if (info->maxArgs == 0) { if (peek("(")) { p++; if (!eat(")")) fail(Err::Syntax); } }
        else if (peek("(")) args = parseArgs();
        else args.push_back(parseUnary());  // sin 30, sqrt 2
        if (static_cast<int>(args.size()) < info->minArgs || static_cast<int>(args.size()) > info->maxArgs) fail(Err::Args, name);
        return clean(call(name, args, env));
    }

    Num applyUser(const std::string& name) {
        const UserFn& fn = env.fns.at(name);
        std::vector<Num> args;
        if (peek("(")) args = parseArgs();
        else if (fn.params.size() == 1) args.push_back(parseUnary());
        if (args.size() != fn.params.size()) fail(Err::Args, name);
        if (depth > 40) fail(Err::Depth);
        std::map<std::string, Num> frame;
        for (size_t i = 0; i < args.size(); i++) frame[fn.params[i]] = args[i];
        Parser inner(fn.body, env, depth + 1);
        inner.locals = &frame;
        const Num v = inner.parseOr();
        if (!inner.atEnd()) fail(Err::Syntax);
        return v;
    }

    Num parsePrimary() {
        ws();
        if (p >= s.size()) fail(Err::Syntax);
        const unsigned char c = static_cast<unsigned char>(s[p]);
        if (c == '(') {
            p++;
            const Num v = parseOr();
            if (!eat(")")) fail(Err::Syntax);
            return v;
        }
        if (c == '|') {
            p++;
            const Num v = parseAdd();  // (the bar closes: it is not the "or" of the programming mode here)
            if (!eat("|")) fail(Err::Syntax);
            return Num(std::abs(v), 0);
        }
        if (std::isdigit(c) || c == '.') return parseNumber();
        if (eat("\xCF\x80")) return {kPi, 0};
        if (eat("\xCF\x86")) { Num v; constant("phi", v); return v; }
        if (eat("\xCF\x84")) { Num v; constant("tau", v); return v; }
        if (eat("\xE2\x88\x9A")) { const Num v = parseUnary(); return clean(call("sqrt", {v}, env)); }
        if (isIdStart(c)) {
            const Known k = knownAt(p);
            if (k.kind == 0) {
                size_t end = p;
                while (end < s.size() && isIdChar(static_cast<unsigned char>(s[end]))) end++;
                fail(Err::Unknown, s.substr(p, end - p));
            }
            p += k.len;
            if (k.kind == 1) return applyBuiltin(k.name);
            if (k.kind == 2) return applyUser(k.name);
            Num v;
            if (k.kind == 3) { lookupVar(k.name, v); return v; }
            if (k.name == "ans") return env.ans;
            constant(k.name, v);
            return v;
        }
        fail(Err::Syntax);
    }
};

// "name = expression" or "name(x, y) = expression": the parts, or false when the text is a plain expression.
inline bool splitDefinition(const std::string& text, std::string& name, std::vector<std::string>& params, std::string& body, bool& isFn) {
    size_t i = 0;
    while (i < text.size() && text[i] == ' ') i++;
    if (i >= text.size() || !isIdStart(static_cast<unsigned char>(text[i]))) return false;
    size_t j = i;
    while (j < text.size() && isIdChar(static_cast<unsigned char>(text[j]))) j++;
    name = text.substr(i, j - i);
    isFn = false;
    params.clear();
    while (j < text.size() && text[j] == ' ') j++;
    if (j < text.size() && text[j] == '(') {
        size_t close = text.find(')', j);
        if (close == std::string::npos) return false;
        std::string list = text.substr(j + 1, close - j - 1), cur;
        for (size_t k = 0; k <= list.size(); k++) {
            if (k == list.size() || list[k] == ',' || list[k] == ';') {
                size_t a = cur.find_first_not_of(' '), b = cur.find_last_not_of(' ');
                if (a == std::string::npos) return false;
                const std::string w = cur.substr(a, b - a + 1);
                for (char ch : w) if (!isIdChar(static_cast<unsigned char>(ch))) return false;
                params.push_back(w);
                cur.clear();
            } else cur += list[k];
        }
        j = close + 1;
        isFn = true;
        while (j < text.size() && text[j] == ' ') j++;
    }
    if (j >= text.size() || text[j] != '=' || (j + 1 < text.size() && text[j + 1] == '=')) return false;
    body = text.substr(j + 1);
    return true;
}
}  // namespace detail

inline bool reserved(const std::string& name) {
    const std::string l = detail::lower(name);
    Num tmp;
    return detail::Parser::builtin(detail::Parser::canonical(l)) || detail::Parser::constant(l, tmp) || l == "ans";
}

inline Result evaluate(const std::string& text, Env& env) {
    Result res;
    try {
        std::string name, body;
        std::vector<std::string> params;
        bool isFn = false;
        if (detail::splitDefinition(text, name, params, body, isFn)) {
            if (reserved(name)) detail::fail(Err::Reserved, name);
            if (isFn) {
                // the body must read: try it with the parameters bound to 1
                std::map<std::string, Num> frame;
                for (const std::string& pn : params) frame[pn] = {1, 0};
                const bool had = env.fns.count(name) > 0;
                const UserFn old = had ? env.fns[name] : UserFn{};
                env.fns[name] = {params, body};
                detail::Parser probe(body, env, 1);
                probe.locals = &frame;
                try {
                    probe.parseOr();
                    if (!probe.atEnd()) detail::fail(Err::Syntax);
                } catch (...) {
                    if (had) env.fns[name] = old; else env.fns.erase(name);
                    // an error that only comes from the sample values (a division by the parameter) is not a bad definition
                    throw;
                }
                res.assigned = name;
                res.value = {0, 0};
                return res;
            }
            detail::Parser parser(body, env);
            const Num v = detail::clean(parser.parseOr());
            if (!parser.atEnd()) detail::fail(Err::Syntax);
            detail::finite(v);
            env.vars[name] = v;
            res.assigned = name;
            res.value = v;
            return res;
        }
        detail::Parser parser(text, env);
        const Num v = detail::clean(parser.parseOr());
        if (!parser.atEnd()) detail::fail(Err::Syntax);
        detail::finite(v);
        res.value = v;
    } catch (const detail::Fail& f) {
        res.err = f.err;
        res.detail = f.detail;
    }
    return res;
}

// ---- writing a number back ---------------------------------------------------------------------------------------------------------------
enum class Style { Auto, Fixed, Scientific, Engineering };
struct Format {
    Style style = Style::Auto;
    int digits = 12;          // significant digits (decimal places for Fixed)
    bool thousands = false;   // a thin space every three digits
    bool trailingZeros = false;
    int base = 10;            // 2, 8, 10 or 16 (the programming mode)
    int wordBits = 64;
};

namespace detail {
inline std::string superscript(int n) {
    static const char* d[10] = {"\xE2\x81\xB0", "\xC2\xB9", "\xC2\xB2", "\xC2\xB3", "\xE2\x81\xB4", "\xE2\x81\xB5", "\xE2\x81\xB6", "\xE2\x81\xB7", "\xE2\x81\xB8", "\xE2\x81\xB9"};
    std::string out = n < 0 ? "\xE2\x81\xBB" : "";
    for (char c : std::to_string(std::abs(n))) out += d[c - '0'];
    return out;
}
inline std::string groupDigits(const std::string& digits, int every, const char* sep) {
    std::string out;
    const int n = static_cast<int>(digits.size());
    for (int i = 0; i < n; i++) {
        if (i > 0 && (n - i) % every == 0) out += sep;
        out += digits[static_cast<size_t>(i)];
    }
    return out;
}
inline std::string stripZeros(std::string s) {
    if (s.find('.') == std::string::npos) return s;
    while (!s.empty() && s.back() == '0') s.pop_back();
    if (!s.empty() && s.back() == '.') s.pop_back();
    return s;
}
inline std::string withSeparators(const std::string& plain, bool thousands) {
    if (!thousands) return plain;
    size_t start = (!plain.empty() && plain[0] == '-') ? 1 : 0, dot = plain.find('.');
    if (dot == std::string::npos) dot = plain.size();
    return plain.substr(0, start) + groupDigits(plain.substr(start, dot - start), 3, "\xE2\x80\x89") + plain.substr(dot);
}
inline std::string realText(long double x, const Format& f) {
    if (std::isnan(x)) return "NaN";
    if (std::isinf(x)) return x < 0 ? "-\xE2\x88\x9E" : "\xE2\x88\x9E";
    if (x == 0) return "0";
    const int digits = std::clamp(f.digits, 1, 17);
    const long double ax = std::fabs(x);
    char buf[512];
    auto scientific = [&](bool engineering) {
        int exp10 = static_cast<int>(std::floor(log10l(ax)));
        long double mant = ax / powl(10.0L, exp10);
        // rounding can carry into the next power of ten (9.9999 -> 10.000)
        std::snprintf(buf, sizeof buf, "%.*Lf", digits - 1, mant);
        if (std::strtold(buf, nullptr) >= 10) { exp10++; mant = ax / powl(10.0L, exp10); }
        int shift = 0;
        if (engineering) { shift = ((exp10 % 3) + 3) % 3; exp10 -= shift; mant *= powl(10.0L, shift); }
        const int decimals = std::max(0, digits - 1 - shift);
        std::snprintf(buf, sizeof buf, "%.*Lf", decimals, mant);
        std::string m = f.trailingZeros ? std::string(buf) : stripZeros(buf);
        return std::string(x < 0 ? "-" : "") + m + "\xC3\x97" "10" + superscript(exp10);
    };
    if (f.style == Style::Scientific) return scientific(false);
    if (f.style == Style::Engineering) return scientific(true);
    if (f.style == Style::Fixed) {
        std::snprintf(buf, sizeof buf, "%.*Lf", std::min(f.digits, 17), x);
        std::string t = f.trailingZeros ? std::string(buf) : stripZeros(buf);
        if (t == "-0") t = "0";
        return withSeparators(t, f.thousands);
    }
    if (ax >= 1e15L || ax < 1e-5L) return scientific(false);
    const int decimals = std::clamp(digits - 1 - static_cast<int>(std::floor(log10l(ax))), 0, 30);
    std::snprintf(buf, sizeof buf, "%.*Lf", decimals, x);
    std::string t = f.trailingZeros ? std::string(buf) : stripZeros(buf);
    if (t == "-0") t = "0";
    return withSeparators(t, f.thousands);
}
}  // namespace detail

// An integer in a base, in the two's complement of the word (a negative number shows its bits).
inline std::string baseText(uint64_t word, int base, int bits) {
    word &= detail::wordMask(bits);
    if (word == 0) return "0";
    std::string out;
    static const char* digit = "0123456789ABCDEF";
    while (word) { out.insert(out.begin(), digit[word % static_cast<unsigned>(base)]); word /= static_cast<unsigned>(base); }
    return out;
}
inline std::string groupedBase(const std::string& digits, int base) {
    if (base == 10) return detail::groupDigits(digits, 3, "\xE2\x80\x89");
    return detail::groupDigits(digits, base == 2 ? 4 : base == 16 ? 4 : 3, "\xE2\x80\x89");
}

inline std::string format(const Num& z, const Format& f, const Env& env) {
    const Num v = detail::clean(z);
    if (f.base != 10 && detail::isReal(v) && detail::isInteger(v.real())) {
        Env tmp = env;
        tmp.wordBits = f.wordBits;
        try { return groupedBase(baseText(detail::toWord(tmp, v), f.base, f.wordBits), f.base); } catch (const detail::Fail&) {}
    }
    if (detail::isReal(v)) return detail::realText(v.real(), f);
    const std::string re = v.real() == 0 ? "" : detail::realText(v.real(), f);
    long double im = v.imag();
    std::string imag = std::fabs(im) == 1 ? "" : detail::realText(std::fabs(im), f);
    imag += "i";
    if (re.empty()) return (im < 0 ? "-" : "") + imag;
    return re + (im < 0 ? " \xE2\x88\x92 " : " + ") + imag;
}

}  // namespace calc
