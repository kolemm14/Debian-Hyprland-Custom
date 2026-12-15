// Tests of the maths of Calculat3 (src/calc/engine.h): the parser, the functions, the programming operations and the way numbers are written.
#include <cstdio>
#include <cstdlib>

#include "../../src/calc/engine.h"

static int failures = 0;
#define CHECK(c) do { if (!(c)) { std::fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #c); failures++; } } while (0)

static calc::Env env;
static std::string eval(const std::string& text, calc::Format f = {}) {
    const calc::Result r = calc::evaluate(text, env);
    if (!r.ok()) return "ERR" + std::to_string(static_cast<int>(r.err));
    return calc::format(r.value, f, env);
}
static calc::Err errOf(const std::string& text) { return calc::evaluate(text, env).err; }

int main() {
    using calc::Err;
    // arithmetic and precedence
    CHECK(eval("1+2*3") == "7");
    CHECK(eval("(1+2)*3") == "9");
    CHECK(eval("2^3^2") == "512");
    CHECK(eval("-2^2") == "-4");
    CHECK(eval("2^-1") == "0.5");
    CHECK(eval("10/4") == "2.5");
    CHECK(eval("0.1+0.2") == "0.3");
    CHECK(eval("7 mod 3") == "1");
    CHECK(eval("-7 mod 3") == "2");
    CHECK(eval("8 \xC3\xB7 2 \xC3\x97 3") == "12");
    CHECK(eval("5 \xE2\x88\x92 8") == "-3");
    // implicit multiplication, constants
    CHECK(eval("2(3+4)") == "14");
    CHECK(eval("2pi") == "6.28318530718");
    CHECK(eval("2\xCF\x80") == "6.28318530718");
    CHECK(eval("e") == "2.71828182846");
    CHECK(eval("pi", {calc::Style::Auto, 5}) == "3.1416");
    // percent
    CHECK(eval("50%") == "0.5");
    CHECK(eval("100+10%") == "110");
    CHECK(eval("200-25%") == "150");
    CHECK(eval("10%*50") == "5");
    // postfix
    CHECK(eval("5!") == "120");
    CHECK(eval("0!") == "1");
    CHECK(eval("3\xC2\xB2") == "9");
    CHECK(eval("|3-7|") == "4");
    CHECK(eval("2\xC2\xB3") == "8");
    CHECK(eval("1.5\xC3\x97" "10\xE2\x81\xBB\xC2\xB3") == "0.0015");
    CHECK(eval("10\xC2\xB9\xE2\x81\xB0") == "10000000000");
    CHECK(eval("\xE2\x88\x9A" "16") == "4");
    // functions and angles
    env.angle = calc::Angle::Deg;
    CHECK(eval("sin(30)") == "0.5");
    CHECK(eval("sin 90") == "1");
    CHECK(eval("cos(180)") == "-1");
    CHECK(eval("sin(180)") == "0");
    CHECK(eval("tan(45)") == "1");
    CHECK(errOf("tan(90)") == Err::Domain);
    CHECK(eval("asin(1)") == "90");
    CHECK(eval("atan(1)") == "45");
    env.angle = calc::Angle::Rad;
    CHECK(eval("sin(pi)") == "0");
    CHECK(eval("cos(pi)") == "-1");
    CHECK(eval("atan(1)", {calc::Style::Auto, 6}) == "0.785398");
    env.angle = calc::Angle::Grad;
    CHECK(eval("sin(100)") == "1");
    CHECK(eval("cos(200)") == "-1");
    env.angle = calc::Angle::Deg;
    CHECK(eval("ln(e)") == "1");
    CHECK(eval("log(1000)") == "3");
    CHECK(eval("log(8,2)") == "3");
    CHECK(eval("log2(1024)") == "10");
    CHECK(eval("sqrt(2)") == "1.41421356237");
    CHECK(eval("cbrt(-27)") == "-3");
    CHECK(eval("root(-8,3)") == "-2");
    CHECK(eval("abs(-5)") == "5");
    CHECK(eval("floor(2.7)") == "2");
    CHECK(eval("ceil(2.1)") == "3");
    CHECK(eval("round(2.5)") == "3");
    CHECK(eval("frac(2.75)") == "0.75");
    CHECK(eval("ncr(5,2)") == "10");
    CHECK(eval("npr(5,2)") == "20");
    CHECK(eval("gcd(12,18)") == "6");
    CHECK(eval("lcm(4,6)") == "12");
    CHECK(eval("max(1,9,4)") == "9");
    CHECK(eval("sum(1,2,3)") == "6");
    CHECK(eval("avg(2,4,6)") == "4");
    CHECK(eval("modexp(4,13,497)") == "445");
    CHECK(eval("gamma(5)") == "24");
    CHECK(eval("1.5!", {calc::Style::Auto, 6}) == "1.32934");
    CHECK(eval("30\xC2\xB0 + 0") == "30");
    // complex numbers
    CHECK(eval("sqrt(-4)") == "2i");
    CHECK(eval("i*i") == "-1");
    CHECK(eval("(1+2i)*(3-i)") == "5 + 5i");
    CHECK(eval("abs(3+4i)") == "5");
    CHECK(eval("e^(i*pi)") == "-1");
    CHECK(eval("re(3+4i)") == "3");
    CHECK(eval("im(3+4i)") == "4");
    CHECK(eval("conj(3+4i)") == "3 \xE2\x88\x92 4i");
    // errors
    CHECK(errOf("1/0") == Err::DivZero);
    CHECK(errOf("1+") == Err::Syntax);
    CHECK(errOf("(1+2") == Err::Syntax);
    CHECK(errOf("foo") == Err::Unknown);
    CHECK(errOf("sin(1,2)") == Err::Args);
    CHECK(errOf("(-1)!") == Err::Domain);
    CHECK(errOf("2000!") == Err::Overflow);
    CHECK(errOf("10^5000") == Err::Overflow);
    CHECK(errOf("") == Err::Syntax);
    // variables and functions
    CHECK(eval("x = 5") == "5");
    CHECK(eval("x*2") == "10");
    CHECK(eval("2x") == "10");
    CHECK(eval("f(a,b) = a*b + 1") == "0");
    CHECK(eval("f(3,4)") == "13");
    CHECK(eval("sq(t) = t^2") == "0");
    CHECK(eval("sq 7") == "49");
    CHECK(errOf("pi = 3") == Err::Reserved);
    CHECK(errOf("g(x) = x +") == Err::Syntax);
    env.ans = {42, 0};
    CHECK(eval("ans+1") == "43");
    // programming: integers and bits
    CHECK(eval("0xFF") == "255");
    CHECK(eval("0b101") == "5");
    CHECK(eval("0o17") == "15");
    CHECK(eval("12 and 10") == "8");
    CHECK(eval("12 or 3") == "15");
    CHECK(eval("12 xor 5") == "9");
    CHECK(eval("1 << 4") == "16");
    CHECK(eval("256 >> 2") == "64");
    env.wordBits = 8;
    CHECK(eval("not 0") == "255");
    CHECK(eval("ones(5)") == "250");
    CHECK(eval("twos(5)") == "251");
    CHECK(eval("1 << 9") == "0");
    env.wordBits = 64;
    CHECK(errOf("1.5 and 1") == Err::NeedInt);
    calc::Format hex; hex.base = 16;
    CHECK(eval("255", hex) == "FF");
    CHECK(eval("65536", hex) == "1\xE2\x80\x89" "0000");
    CHECK(eval("4096", hex) == "1000");
    calc::Format bin; bin.base = 2; bin.wordBits = 8;
    CHECK(eval("-1", bin) == "1111\xE2\x80\x89" "1111");
    CHECK(eval("5", bin) == "101");
    // writing numbers
    CHECK(eval("1/3") == "0.333333333333");
    CHECK(eval("1e15") == "1\xC3\x97" "10\xC2\xB9\xE2\x81\xB5");
    CHECK(eval("0.000001234") == "1.234\xC3\x97" "10\xE2\x81\xBB\xE2\x81\xB6");
    CHECK(eval("123456789") == "123456789");
    calc::Format thousands; thousands.thousands = true;
    CHECK(eval("1234567.5", thousands) == "1\xE2\x80\x89" "234\xE2\x80\x89" "567.5");
    CHECK(eval("1\xE2\x80\x89" "234 + 1") == "1235");
    calc::Format sci; sci.style = calc::Style::Scientific; sci.digits = 4;
    CHECK(eval("12345", sci) == "1.235\xC3\x97" "10\xE2\x81\xB4");
    CHECK(eval("9.99999", sci) == "1\xC3\x97" "10\xC2\xB9");
    calc::Format eng; eng.style = calc::Style::Engineering; eng.digits = 4;
    CHECK(eval("12345", eng) == "12.35\xC3\x97" "10\xC2\xB3");
    calc::Format fixed; fixed.style = calc::Style::Fixed; fixed.digits = 2;
    CHECK(eval("3.14159", fixed) == "3.14");
    fixed.trailingZeros = true;
    CHECK(eval("3", fixed) == "3.00");
    CHECK(eval("0") == "0");
    CHECK(eval("-0.5") == "-0.5");
    if (failures == 0) std::puts("calc: all passed");
    return failures ? 1 : 0;
}
