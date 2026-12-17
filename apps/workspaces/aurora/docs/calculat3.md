[← end4pC docs](README.md)

# Calculat3: the calculator

A calculator that is a program of its own (`end4pC-calculat3`, or `end4pC calculat3 [expression]`). It looks like the rest of the shell, and its window is always floating and in the middle of the screen (a window rule in `hyprland/end4pC.lua`). No toolkit.

## Launching it

- **Application menu / launcher:** look for **Calculat3**. From a terminal or a key bind: `end4pC calculat3`, or `end4pC calculat3 "2^10 + sqrt(16)"` to start on an expression. In Tools > Keybinds it is a Shell action.

## Modes (Ctrl+1 to Ctrl+4)

- **Basic:** digits, the four operations, percent, parentheses, square root, powers, memory of the last answer (`ans`).
- **Scientific:** trigonometry and its inverses, hyperbolic functions, logarithms, powers and roots, factorial, combinations and permutations, gcd and lcm, constants (π, e, φ, τ), complex numbers (`sqrt(-4)` is `2i`), and the angle unit (Degrees, Radians, Gradians).
- **Programming:** integers in binary, octal, decimal and hexadecimal shown at once, word sizes of 8, 16, 32 and 64 bits, and `and`, `or`, `xor`, `not`, shifts. Digits that do not belong to the base are disabled.
- **Convert:** units of length, mass, temperature, speed, area, volume, time, data and more (the same ones as Fil3s and Tools), with a swap button.

## Typing

- You can type with the keyboard or press the keys. The expression has a caret and a selection; the result is shown live under it, and Enter keeps it as the new expression.
- Implicit multiplication (`2π`, `3(4+5)`), percent in a sum (`100 + 10%` is 110), `×`, `÷`, `−`, `√`, superscript powers (`x²`) and `|x|` for the absolute value are understood.
- Ctrl+C / Ctrl+X / Ctrl+V / Ctrl+A copy, cut, paste and select all. Up and Down walk through the history.

## Side panel (Ctrl+H, window wide enough)

- **History:** every result, kept between sessions; click one to reuse it.
- **Variables:** `x = 5` stores a variable; it is saved.
- **Functions:** `f(x) = x^2 + 1` defines a function; it is saved.

## Settings

The gear: the angle unit, the number format (Auto, Fixed, Scientific, Engineering), the number of digits, the thousands separator and trailing zeros. They are kept in `~/.local/share/end4pC/calculat3.txt`.
