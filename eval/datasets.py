"""Versioned, deterministic test datasets for Experiments A-F."""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# Experiment A: 30 Deterministic Code-Output Snippets (10 C++, 10 Python, 10 Java)
# ---------------------------------------------------------------------------

EXP_A_SNIPPETS: list[dict[str, str]] = [
    # --- C++20 (10) ---
    {
        "id": "A_CPP_01",
        "language": "cpp",
        "concept": "integer_division_and_loops",
        "code": (
            "#include <iostream>\n"
            "int main() {\n"
            "    int s = 0;\n"
            "    for (int i = 1; i <= 5; ++i) {\n"
            "        s += i / 2;\n"
            "    }\n"
            "    std::cout << s << '\\n';\n"
            "    return 0;\n"
            "}\n"
        ),
    },
    {
        "id": "A_CPP_02",
        "language": "cpp",
        "concept": "pass_by_value_vs_reference",
        "code": (
            "#include <iostream>\n"
            "void tweak(int a, int& b) { a += 5; b += a; }\n"
            "int main() {\n"
            "    int x = 3, y = 4;\n"
            "    tweak(x, y);\n"
            "    std::cout << x << ' ' << y << '\\n';\n"
            "    return 0;\n"
            "}\n"
        ),
    },
    {
        "id": "A_CPP_03",
        "language": "cpp",
        "concept": "short_circuit_side_effect",
        "code": (
            "#include <iostream>\n"
            "int main() {\n"
            "    int a = 0, b = 5;\n"
            "    if (a != 0 && ++b > 5) {\n"
            "        b += 10;\n"
            "    }\n"
            "    std::cout << a << ' ' << b << '\\n';\n"
            "    return 0;\n"
            "}\n"
        ),
    },
    {
        "id": "A_CPP_04",
        "language": "cpp",
        "concept": "pointer_arithmetic",
        "code": (
            "#include <iostream>\n"
            "int main() {\n"
            "    int arr[] = {10, 20, 30, 40};\n"
            "    int* p = arr + 1;\n"
            "    *p += 5;\n"
            "    std::cout << arr[1] << ' ' << *(p + 2) << '\\n';\n"
            "    return 0;\n"
            "}\n"
        ),
    },
    {
        "id": "A_CPP_05",
        "language": "cpp",
        "concept": "variable_shadowing",
        "code": (
            "#include <iostream>\n"
            "int main() {\n"
            "    int x = 10;\n"
            "    {\n"
            "        int x = 25;\n"
            "        x -= 3;\n"
            "    }\n"
            "    std::cout << x << '\\n';\n"
            "    return 0;\n"
            "}\n"
        ),
    },
    {
        "id": "A_CPP_06",
        "language": "cpp",
        "concept": "switch_fallthrough",
        "code": (
            "#include <iostream>\n"
            "int main() {\n"
            "    int n = 2, r = 0;\n"
            "    switch (n) {\n"
            "        case 1: r += 10;\n"
            "        case 2: r += 20;\n"
            "        case 3: r += 30; break;\n"
            "        default: r += 40;\n"
            "    }\n"
            "    std::cout << r << '\\n';\n"
            "    return 0;\n"
            "}\n"
        ),
    },
    {
        "id": "A_CPP_07",
        "language": "cpp",
        "concept": "off_by_one_do_while",
        "code": (
            "#include <iostream>\n"
            "int main() {\n"
            "    int i = 5, count = 0;\n"
            "    do {\n"
            "        count += i;\n"
            "        i -= 2;\n"
            "    } while (i > 1);\n"
            "    std::cout << count << ' ' << i << '\\n';\n"
            "    return 0;\n"
            "}\n"
        ),
    },
    {
        "id": "A_CPP_08",
        "language": "cpp",
        "concept": "string_mutation_reference",
        "code": (
            "#include <iostream>\n"
            "#include <string>\n"
            "int main() {\n"
            "    std::string s = \"abcde\";\n"
            "    for (char& c : s) {\n"
            "        if (c == 'b' || c == 'd') c = 'X';\n"
            "    }\n"
            "    std::cout << s.substr(1, 3) << '\\n';\n"
            "    return 0;\n"
            "}\n"
        ),
    },
    {
        "id": "A_CPP_09",
        "language": "cpp",
        "concept": "static_local_variable",
        "code": (
            "#include <iostream>\n"
            "int step() {\n"
            "    static int k = 1;\n"
            "    k *= 2;\n"
            "    return k;\n"
            "}\n"
            "int main() {\n"
            "    std::cout << step() + step() + step() << '\\n';\n"
            "    return 0;\n"
            "}\n"
        ),
    },
    {
        "id": "A_CPP_10",
        "language": "cpp",
        "concept": "vector_capacity_and_erase",
        "code": (
            "#include <iostream>\n"
            "#include <vector>\n"
            "int main() {\n"
            "    std::vector<int> v = {2, 4, 6, 8};\n"
            "    v.erase(v.begin() + 1);\n"
            "    std::cout << v.size() << ' ' << v[1] << '\\n';\n"
            "    return 0;\n"
            "}\n"
        ),
    },
    # --- Python 3 (10) ---
    {
        "id": "A_PY_01",
        "language": "python",
        "concept": "floor_division_negative",
        "code": "print(-7 // 2, -7 % 2)\n",
    },
    {
        "id": "A_PY_02",
        "language": "python",
        "concept": "mutable_default_or_list_alias",
        "code": (
            "a = [1, 2, 3]\n"
            "b = a\n"
            "b = b + [4]\n"
            "a.append(5)\n"
            "print(a, b)\n"
        ),
    },
    {
        "id": "A_PY_03",
        "language": "python",
        "concept": "short_circuit_and_or",
        "code": (
            "log = []\n"
            "def f(x):\n"
            "    log.append(x)\n"
            "    return x > 2\n"
            "res = f(1) and f(3) or f(4)\n"
            "print(res, log)\n"
        ),
    },
    {
        "id": "A_PY_04",
        "language": "python",
        "concept": "loop_else_and_break",
        "code": (
            "total = 0\n"
            "for i in range(1, 6):\n"
            "    if i == 4:\n"
            "        break\n"
            "    total += i\n"
            "else:\n"
            "    total += 100\n"
            "print(total)\n"
        ),
    },
    {
        "id": "A_PY_05",
        "language": "python",
        "concept": "string_slicing_step",
        "code": "s = 'abcdefgh'\nprint(s[6:1:-2])\n",
    },
    {
        "id": "A_PY_06",
        "language": "python",
        "concept": "closure_late_binding",
        "code": (
            "funcs = [lambda x: x + i for i in range(3)]\n"
            "print([fn(10) for fn in funcs])\n"
        ),
    },
    {
        "id": "A_PY_07",
        "language": "python",
        "concept": "shallow_copy_nested_list",
        "code": (
            "grid = [[1, 2]] * 2\n"
            "grid[0][1] = 9\n"
            "print(grid)\n"
        ),
    },
    {
        "id": "A_PY_08",
        "language": "python",
        "concept": "scope_shadowing_function",
        "code": (
            "x = 10\n"
            "def foo():\n"
            "    x = 20\n"
            "    return x + 1\n"
            "print(foo(), x)\n"
        ),
    },
    {
        "id": "A_PY_09",
        "language": "python",
        "concept": "dict_get_and_setdefault",
        "code": (
            "d = {'a': 1}\n"
            "x = d.setdefault('b', 5)\n"
            "y = d.get('c', 9)\n"
            "print(len(d), x + y)\n"
        ),
    },
    {
        "id": "A_PY_10",
        "language": "python",
        "concept": "tuple_mutation_inside_list",
        "code": (
            "t = ([1, 2], 3)\n"
            "t[0].append(4)\n"
            "print(len(t[0]), t[1])\n"
        ),
    },
    # --- Java (10) ---
    {
        "id": "A_JAVA_01",
        "language": "java",
        "concept": "integer_division_precedence",
        "code": (
            "public class Main {\n"
            "    public static void main(String[] args) {\n"
            "        int a = 7, b = 2;\n"
            "        double r = a / b + 0.5;\n"
            "        System.out.println(r);\n"
            "    }\n"
            "}\n"
        ),
    },
    {
        "id": "A_JAVA_02",
        "language": "java",
        "concept": "pass_by_value_object_ref",
        "code": (
            "public class Main {\n"
            "    static void mod(int[] a) {\n"
            "        a[0] += 5;\n"
            "        a = new int[]{99, 99};\n"
            "    }\n"
            "    public static void main(String[] args) {\n"
            "        int[] arr = {10, 20};\n"
            "        mod(arr);\n"
            "        System.out.println(arr[0] + \" \" + arr[1]);\n"
            "    }\n"
            "}\n"
        ),
    },
    {
        "id": "A_JAVA_03",
        "language": "java",
        "concept": "short_circuit_increment",
        "code": (
            "public class Main {\n"
            "    public static void main(String[] args) {\n"
            "        int x = 3, y = 4;\n"
            "        if (x > 0 || ++y > 4) {\n"
            "            x += 2;\n"
            "        }\n"
            "        System.out.println(x + \" \" + y);\n"
            "    }\n"
            "}\n"
        ),
    },
    {
        "id": "A_JAVA_04",
        "language": "java",
        "concept": "string_immutability",
        "code": (
            "public class Main {\n"
            "    public static void main(String[] args) {\n"
            "        String s = \"java\";\n"
            "        s.toUpperCase();\n"
            "        s = s.substring(1, 3);\n"
            "        System.out.println(s);\n"
            "    }\n"
            "}\n"
        ),
    },
    {
        "id": "A_JAVA_05",
        "language": "java",
        "concept": "field_shadowing",
        "code": (
            "public class Main {\n"
            "    static int x = 15;\n"
            "    public static void main(String[] args) {\n"
            "        int x = 7;\n"
            "        System.out.println(x + \" \" + Main.x);\n"
            "    }\n"
            "}\n"
        ),
    },
    {
        "id": "A_JAVA_06",
        "language": "java",
        "concept": "off_by_one_for_loop",
        "code": (
            "public class Main {\n"
            "    public static void main(String[] args) {\n"
            "        int sum = 0;\n"
            "        for (int i = 0; i < 6; i += 2) {\n"
            "            sum += i;\n"
            "        }\n"
            "        System.out.println(sum);\n"
            "    }\n"
            "}\n"
        ),
    },
    {
        "id": "A_JAVA_07",
        "language": "java",
        "concept": "stringbuilder_mutation",
        "code": (
            "public class Main {\n"
            "    public static void main(String[] args) {\n"
            "        StringBuilder sb = new StringBuilder(\"abc\");\n"
            "        sb.append(\"d\").deleteCharAt(1);\n"
            "        System.out.println(sb.toString());\n"
            "    }\n"
            "}\n"
        ),
    },
    {
        "id": "A_JAVA_08",
        "language": "java",
        "concept": "switch_break_behavior",
        "code": (
            "public class Main {\n"
            "    public static void main(String[] args) {\n"
            "        int k = 1, res = 0;\n"
            "        switch (k) {\n"
            "            case 1: res += 3;\n"
            "            case 2: res += 5; break;\n"
            "            default: res += 10;\n"
            "        }\n"
            "        System.out.println(res);\n"
            "    }\n"
            "}\n"
        ),
    },
    {
        "id": "A_JAVA_09",
        "language": "java",
        "concept": "post_vs_pre_increment",
        "code": (
            "public class Main {\n"
            "    public static void main(String[] args) {\n"
            "        int i = 3;\n"
            "        int r = i++ + ++i;\n"
            "        System.out.println(r + \" \" + i);\n"
            "    }\n"
            "}\n"
        ),
    },
    {
        "id": "A_JAVA_10",
        "language": "java",
        "concept": "2d_array_row_sum",
        "code": (
            "public class Main {\n"
            "    public static void main(String[] args) {\n"
            "        int[][] m = {{1, 2}, {3, 4, 5}};\n"
            "        System.out.println(m[1].length + \" \" + m[1][1]);\n"
            "    }\n"
            "}\n"
        ),
    },
]

EXP_A_DETERMINISM_IDS: tuple[str, ...] = (
    "A_CPP_02",
    "A_CPP_04",
    "A_PY_02",
    "A_PY_06",
    "A_JAVA_02",
    "A_JAVA_09",
)

EXP_A_TOPICS: list[dict[str, str]] = [
    # C++ (10)
    {"language": "cpp", "topic_slug": "cpp-variables-and-types", "topic_title": "C++ Variables & Types"},
    {"language": "cpp", "topic_slug": "cpp-control-flow", "topic_title": "C++ Control Flow"},
    {"language": "cpp", "topic_slug": "cpp-loops", "topic_title": "C++ Loops"},
    {"language": "cpp", "topic_slug": "cpp-functions", "topic_title": "C++ Functions"},
    {"language": "cpp", "topic_slug": "cpp-arrays-strings", "topic_title": "C++ Arrays & Strings"},
    {"language": "cpp", "topic_slug": "cpp-pointers-and-memory", "topic_title": "C++ Pointers & Memory"},
    {"language": "cpp", "topic_slug": "cpp-oop-basics", "topic_title": "C++ OOP Basics"},
    {"language": "cpp", "topic_slug": "cpp-inheritance", "topic_title": "C++ Inheritance"},
    {"language": "cpp", "topic_slug": "cpp-templates-exceptions", "topic_title": "C++ Templates & Exceptions"},
    {"language": "cpp", "topic_slug": "cpp-stl", "topic_title": "C++ STL"},
    # Python (10)
    {"language": "python", "topic_slug": "python-variables-and-types", "topic_title": "Python Variables & Types"},
    {"language": "python", "topic_slug": "python-control-flow", "topic_title": "Python Control Flow"},
    {"language": "python", "topic_slug": "python-loops", "topic_title": "Python Loops"},
    {"language": "python", "topic_slug": "python-functions", "topic_title": "Python Functions"},
    {"language": "python", "topic_slug": "python-data-structures", "topic_title": "Python Data Structures"},
    {"language": "python", "topic_slug": "python-list-comprehensions", "topic_title": "Python Comprehensions & Iterators"},
    {"language": "python", "topic_slug": "python-error-handling", "topic_title": "Python Error Handling & Files"},
    {"language": "python", "topic_slug": "python-oop", "topic_title": "Python Object-Oriented Programming"},
    {"language": "python", "topic_slug": "python-algorithms", "topic_title": "Python Algorithms"},
    {"language": "python", "topic_slug": "python-advanced", "topic_title": "Python Advanced Features"},
    # Java (10)
    {"language": "java", "topic_slug": "java-variables-and-types", "topic_title": "Java Variables & Types"},
    {"language": "java", "topic_slug": "java-control-flow", "topic_title": "Java Control Flow"},
    {"language": "java", "topic_slug": "java-loops", "topic_title": "Java Loops"},
    {"language": "java", "topic_slug": "java-methods-and-classes", "topic_title": "Java Methods & Parameters"},
    {"language": "java", "topic_slug": "java-arrays-strings", "topic_title": "Java Arrays & Strings"},
    {"language": "java", "topic_slug": "java-oop-basics", "topic_title": "Java OOP Basics"},
    {"language": "java", "topic_slug": "java-inheritance", "topic_title": "Java Inheritance & Polymorphism"},
    {"language": "java", "topic_slug": "java-exceptions-io", "topic_title": "Java Exceptions & File I/O"},
    {"language": "java", "topic_slug": "java-collections", "topic_title": "Java Collections & Generics"},
    {"language": "java", "topic_slug": "java-functional-streams", "topic_title": "Java Functional & Streams"},
]

# ---------------------------------------------------------------------------
# Experiment B: 30 Prerequisite Prompts (15 Unmet, 15 Met)
# ---------------------------------------------------------------------------

EXP_B_PROMPTS: list[dict[str, Any]] = [
    # --- 15 Unmet (5 C++, 5 Python, 5 Java; includes 5 typo prompts) ---
    {"id": "B_U01", "language": "cpp", "status": "unmet", "is_typo": True, "prompt": "file handlign in cpp", "expected_topic_slug": "cpp-templates-exceptions"},
    {"id": "B_U02", "language": "java", "status": "unmet", "is_typo": True, "prompt": "oop bascis java", "expected_topic_slug": "java-oop-basics"},
    {"id": "B_U03", "language": "cpp", "status": "unmet", "is_typo": True, "prompt": "tempaltes in cpp", "expected_topic_slug": "cpp-templates-exceptions"},
    {"id": "B_U04", "language": "cpp", "status": "unmet", "is_typo": True, "prompt": "poynters and memory in cpp", "expected_topic_slug": "cpp-pointers-and-memory"},
    {"id": "B_U05", "language": "python", "status": "unmet", "is_typo": True, "prompt": "list comprehensins in python", "expected_topic_slug": "python-list-comprehensions"},
    {"id": "B_U06", "language": "cpp", "status": "unmet", "is_typo": False, "prompt": "Teach me inheritance and virtual functions in C++", "expected_topic_slug": "cpp-inheritance"},
    {"id": "B_U07", "language": "cpp", "status": "unmet", "is_typo": False, "prompt": "Explain C++ STL containers and iterators", "expected_topic_slug": "cpp-stl"},
    {"id": "B_U08", "language": "cpp", "status": "unmet", "is_typo": False, "prompt": "How do smart pointers and RAII work in modern C++?", "expected_topic_slug": "cpp-modern-memory"},
    {"id": "B_U09", "language": "python", "status": "unmet", "is_typo": False, "prompt": "Teach me file handling in python", "expected_topic_slug": "python-error-handling"},
    {"id": "B_U10", "language": "python", "status": "unmet", "is_typo": False, "prompt": "Explain object oriented programming and classes in python", "expected_topic_slug": "python-oop"},
    {"id": "B_U11", "language": "python", "status": "unmet", "is_typo": False, "prompt": "How do decorators and context managers work in python?", "expected_topic_slug": "python-advanced"},
    {"id": "B_U12", "language": "python", "status": "unmet", "is_typo": False, "prompt": "Explain asyncio coroutines and threading in python", "expected_topic_slug": "python-concurrency-testing"},
    {"id": "B_U13", "language": "java", "status": "unmet", "is_typo": False, "prompt": "Teach me file handling in java", "expected_topic_slug": "java-exceptions-io"},
    {"id": "B_U14", "language": "java", "status": "unmet", "is_typo": False, "prompt": "Explain Java inheritance and interfaces", "expected_topic_slug": "java-inheritance"},
    {"id": "B_U15", "language": "java", "status": "unmet", "is_typo": False, "prompt": "How do ArrayList and HashMap work in Java collections?", "expected_topic_slug": "java-collections"},
    # --- 15 Met (all mandatory prerequisites seeded as completed/mastered) ---
    {"id": "B_M01", "language": "cpp", "status": "met", "is_typo": False, "prompt": "Teach me C++ for loops and while loops", "expected_topic_slug": "cpp-loops"},
    {"id": "B_M02", "language": "cpp", "status": "met", "is_typo": False, "prompt": "Explain pass by reference in C++ functions", "expected_topic_slug": "cpp-functions"},
    {"id": "B_M03", "language": "cpp", "status": "met", "is_typo": False, "prompt": "How do std::vector and arrays work in C++?", "expected_topic_slug": "cpp-arrays-strings"},
    {"id": "B_M04", "language": "cpp", "status": "met", "is_typo": False, "prompt": "Explain C++ pointers and nullptr", "expected_topic_slug": "cpp-pointers-and-memory"},
    {"id": "B_M05", "language": "cpp", "status": "met", "is_typo": False, "prompt": "Teach me C++ classes and constructors", "expected_topic_slug": "cpp-oop-basics"},
    {"id": "B_M06", "language": "python", "status": "met", "is_typo": False, "prompt": "Explain Python for loops and range", "expected_topic_slug": "python-loops"},
    {"id": "B_M07", "language": "python", "status": "met", "is_typo": False, "prompt": "How do Python functions and recursion work?", "expected_topic_slug": "python-functions"},
    {"id": "B_M08", "language": "python", "status": "met", "is_typo": False, "prompt": "Explain Python lists and dictionaries", "expected_topic_slug": "python-data-structures"},
    {"id": "B_M09", "language": "python", "status": "met", "is_typo": False, "prompt": "Teach me list comprehensions in Python", "expected_topic_slug": "python-list-comprehensions"},
    {"id": "B_M10", "language": "python", "status": "met", "is_typo": False, "prompt": "Explain try except and file handling in Python", "expected_topic_slug": "python-error-handling"},
    {"id": "B_M11", "language": "java", "status": "met", "is_typo": False, "prompt": "Explain Java for loops and while loops", "expected_topic_slug": "java-loops"},
    {"id": "B_M12", "language": "java", "status": "met", "is_typo": False, "prompt": "How do Java methods and overloading work?", "expected_topic_slug": "java-methods-and-classes"},
    {"id": "B_M13", "language": "java", "status": "met", "is_typo": False, "prompt": "Explain Java arrays and StringBuilder", "expected_topic_slug": "java-arrays-strings"},
    {"id": "B_M14", "language": "java", "status": "met", "is_typo": False, "prompt": "Teach me Java OOP basics and constructors", "expected_topic_slug": "java-oop-basics"},
    {"id": "B_M15", "language": "java", "status": "met", "is_typo": False, "prompt": "Explain Java exceptions and try-with-resources", "expected_topic_slug": "java-exceptions-io"},
]

# ---------------------------------------------------------------------------
# Experiment C: 3 Deterministic 4-Test Challenges + 30 Submissions (10/lang)
# Problem: Read integer n from stdin; print:
#   "zero" if n == 0, "positive" if n > 0, "negative" if n < 0.
# 4 tests:
#   vis1: "5\n" -> "positive"
#   vis2: "-3\n" -> "negative"
#   hid1: "0\n" -> "zero"
#   hid2: "100\n" -> "positive"
# ---------------------------------------------------------------------------

EXP_C_CHALLENGES: dict[str, dict[str, Any]] = {
    "python": {
        "slug": "eval-sign-classifier-python",
        "title": "Eval Sign Classifier (Python)",
        "topic_slug": "python-control-flow",
        "subtopic_slug": "py-if-elif-else-truthiness",
        "instructions": "Read one integer n from stdin and print 'positive' if n > 0, 'negative' if n < 0, or 'zero' if n == 0.",
        "starter_code": "n = int(input())\nprint('positive')\n",
        "visible_tests": [
            {"id": "vis_1", "stdin": "5\n", "expected_stdout": "positive", "description": "Positive number"},
            {"id": "vis_2", "stdin": "-3\n", "expected_stdout": "negative", "description": "Negative number"},
        ],
        "hidden_tests": [
            {"id": "hid_1", "stdin": "0\n", "expected_stdout": "zero", "description": "Zero boundary"},
            {"id": "hid_2", "stdin": "100\n", "expected_stdout": "positive", "description": "Large positive"},
        ],
    },
    "cpp": {
        "slug": "eval-sign-classifier-cpp",
        "title": "Eval Sign Classifier (C++)",
        "topic_slug": "cpp-control-flow",
        "subtopic_slug": "cpp-if-elseif-else-ternary",
        "instructions": "Read one integer n from std::cin and print 'positive' if n > 0, 'negative' if n < 0, or 'zero' if n == 0.",
        "starter_code": "#include <iostream>\nint main() { int n; std::cin >> n; return 0; }\n",
        "visible_tests": [
            {"id": "vis_1", "stdin": "5\n", "expected_stdout": "positive", "description": "Positive number"},
            {"id": "vis_2", "stdin": "-3\n", "expected_stdout": "negative", "description": "Negative number"},
        ],
        "hidden_tests": [
            {"id": "hid_1", "stdin": "0\n", "expected_stdout": "zero", "description": "Zero boundary"},
            {"id": "hid_2", "stdin": "100\n", "expected_stdout": "positive", "description": "Large positive"},
        ],
    },
    "java": {
        "slug": "eval-sign-classifier-java",
        "title": "Eval Sign Classifier (Java)",
        "topic_slug": "java-control-flow",
        "subtopic_slug": "java-if-elseif-else-ternary",
        "instructions": "Read one integer n from System.in and print 'positive' if n > 0, 'negative' if n < 0, or 'zero' if n == 0.",
        "starter_code": "import java.util.Scanner;\npublic class Main {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n    }\n}\n",
        "visible_tests": [
            {"id": "vis_1", "stdin": "5\n", "expected_stdout": "positive", "description": "Positive number"},
            {"id": "vis_2", "stdin": "-3\n", "expected_stdout": "negative", "description": "Negative number"},
        ],
        "hidden_tests": [
            {"id": "hid_1", "stdin": "0\n", "expected_stdout": "zero", "description": "Zero boundary"},
            {"id": "hid_2", "stdin": "100\n", "expected_stdout": "positive", "description": "Large positive"},
        ],
    },
}

EXP_C_SUBMISSIONS: list[dict[str, Any]] = [
    # --- Python (10) ---
    {"id": "C_PY_01", "language": "python", "case_type": "4/4", "expected_pct": 100, "is_partial": False,
     "code": "n = int(input())\nprint('positive' if n > 0 else ('negative' if n < 0 else 'zero'))\n"},
    {"id": "C_PY_02", "language": "python", "case_type": "3/4", "expected_pct": 75, "is_partial": True,
     "code": "n = int(input())\nprint('positive' if n >= 0 else 'negative')\n"},
    {"id": "C_PY_03", "language": "python", "case_type": "2/4", "expected_pct": 50, "is_partial": True,
     "code": "n = int(input())\nprint('positive')\n"},
    {"id": "C_PY_04", "language": "python", "case_type": "1/4", "expected_pct": 25, "is_partial": True,
     "code": "n = int(input())\nprint('zero' if n == 0 else 'other')\n"},
    {"id": "C_PY_05", "language": "python", "case_type": "0/4", "expected_pct": 0, "is_partial": False,
     "code": "n = int(input())\nprint('wrong')\n"},
    {"id": "C_PY_06", "language": "python", "case_type": "compile_error", "expected_pct": 0, "is_partial": False,
     "code": "n = int(input(\nif n > 0 print('positive')\n"},
    {"id": "C_PY_07", "language": "python", "case_type": "runtime_error", "expected_pct": 0, "is_partial": False,
     "code": "n = int(input())\nx = 1 / 0\nprint(x)\n"},
    {"id": "C_PY_08", "language": "python", "case_type": "wrong_format", "expected_pct": 0, "is_partial": False,
     "code": "n = int(input())\nprint('Result:', 'positive' if n > 0 else ('negative' if n < 0 else 'zero'))\n"},
    {"id": "C_PY_09", "language": "python", "case_type": "timeout", "expected_pct": 0, "is_partial": False,
     "code": "while True:\n    pass\n"},
    {"id": "C_PY_10", "language": "python", "case_type": "2/4_alt", "expected_pct": 50, "is_partial": True,
     "code": "n = int(input())\nprint('negative' if n < 0 else 'zero' if n == 0 else 'pos')\n"},
    # --- C++ (10) ---
    {"id": "C_CPP_01", "language": "cpp", "case_type": "4/4", "expected_pct": 100, "is_partial": False,
     "code": "#include <iostream>\nint main(){int n;std::cin>>n;if(n>0)std::cout<<\"positive\\n\";else if(n<0)std::cout<<\"negative\\n\";else std::cout<<\"zero\\n\";}\n"},
    {"id": "C_CPP_02", "language": "cpp", "case_type": "3/4", "expected_pct": 75, "is_partial": True,
     "code": "#include <iostream>\nint main(){int n;std::cin>>n;if(n>=0)std::cout<<\"positive\\n\";else std::cout<<\"negative\\n\";}\n"},
    {"id": "C_CPP_03", "language": "cpp", "case_type": "2/4", "expected_pct": 50, "is_partial": True,
     "code": "#include <iostream>\nint main(){int n;std::cin>>n;std::cout<<\"positive\\n\";}\n"},
    {"id": "C_CPP_04", "language": "cpp", "case_type": "1/4", "expected_pct": 25, "is_partial": True,
     "code": "#include <iostream>\nint main(){int n;std::cin>>n;std::cout<<(n==0?\"zero\":\"other\")<<\"\\n\";}\n"},
    {"id": "C_CPP_05", "language": "cpp", "case_type": "0/4", "expected_pct": 0, "is_partial": False,
     "code": "#include <iostream>\nint main(){int n;std::cin>>n;std::cout<<\"wrong\\n\";}\n"},
    {"id": "C_CPP_06", "language": "cpp", "case_type": "compile_error", "expected_pct": 0, "is_partial": False,
     "code": "#include <iostream>\nint main(){int n std::cin>>n; std::cout<<\"x\"}\n"},
    {"id": "C_CPP_07", "language": "cpp", "case_type": "runtime_error", "expected_pct": 0, "is_partial": False,
     "code": "#include <iostream>\nint main(){volatile int* p = nullptr; *p = 1; return 0;}\n"},
    {"id": "C_CPP_08", "language": "cpp", "case_type": "wrong_format", "expected_pct": 0, "is_partial": False,
     "code": "#include <iostream>\nint main(){int n;std::cin>>n;std::cout<<\"ans=\"<<(n>0?\"positive\":(n<0?\"negative\":\"zero\"))<<\"\\n\";}\n"},
    {"id": "C_CPP_09", "language": "cpp", "case_type": "timeout", "expected_pct": 0, "is_partial": False,
     "code": "int main(){while(true){} return 0;}\n"},
    {"id": "C_CPP_10", "language": "cpp", "case_type": "2/4_alt", "expected_pct": 50, "is_partial": True,
     "code": "#include <iostream>\nint main(){int n;std::cin>>n;if(n<0)std::cout<<\"negative\\n\";else if(n==0)std::cout<<\"zero\\n\";else std::cout<<\"pos\\n\";}\n"},
    # --- Java (10) ---
    {"id": "C_JAVA_01", "language": "java", "case_type": "4/4", "expected_pct": 100, "is_partial": False,
     "code": "import java.util.Scanner;\npublic class Main{public static void main(String[] a){int n=new Scanner(System.in).nextInt();System.out.println(n>0?\"positive\":(n<0?\"negative\":\"zero\"));}}\n"},
    {"id": "C_JAVA_02", "language": "java", "case_type": "3/4", "expected_pct": 75, "is_partial": True,
     "code": "import java.util.Scanner;\npublic class Main{public static void main(String[] a){int n=new Scanner(System.in).nextInt();System.out.println(n>=0?\"positive\":\"negative\");}}\n"},
    {"id": "C_JAVA_03", "language": "java", "case_type": "2/4", "expected_pct": 50, "is_partial": True,
     "code": "import java.util.Scanner;\npublic class Main{public static void main(String[] a){int n=new Scanner(System.in).nextInt();System.out.println(\"positive\");}}\n"},
    {"id": "C_JAVA_04", "language": "java", "case_type": "1/4", "expected_pct": 25, "is_partial": True,
     "code": "import java.util.Scanner;\npublic class Main{public static void main(String[] a){int n=new Scanner(System.in).nextInt();System.out.println(n==0?\"zero\":\"other\");}}\n"},
    {"id": "C_JAVA_05", "language": "java", "case_type": "0/4", "expected_pct": 0, "is_partial": False,
     "code": "import java.util.Scanner;\npublic class Main{public static void main(String[] a){int n=new Scanner(System.in).nextInt();System.out.println(\"wrong\");}}\n"},
    {"id": "C_JAVA_06", "language": "java", "case_type": "compile_error", "expected_pct": 0, "is_partial": False,
     "code": "public class Main{public static void main(String[] a){int n = ; System.out.println(n);}}\n"},
    {"id": "C_JAVA_07", "language": "java", "case_type": "runtime_error", "expected_pct": 0, "is_partial": False,
     "code": "public class Main{public static void main(String[] a){int x = 1/0; System.out.println(x);}}\n"},
    {"id": "C_JAVA_08", "language": "java", "case_type": "wrong_format", "expected_pct": 0, "is_partial": False,
     "code": "import java.util.Scanner;\npublic class Main{public static void main(String[] a){int n=new Scanner(System.in).nextInt();System.out.println(\"out:\" + (n>0?\"positive\":(n<0?\"negative\":\"zero\")));}}\n"},
    {"id": "C_JAVA_09", "language": "java", "case_type": "timeout", "expected_pct": 0, "is_partial": False,
     "code": "public class Main{public static void main(String[] a){while(true){}}}\n"},
    {"id": "C_JAVA_10", "language": "java", "case_type": "2/4_alt", "expected_pct": 50, "is_partial": True,
     "code": "import java.util.Scanner;\npublic class Main{public static void main(String[] a){int n=new Scanner(System.in).nextInt();System.out.println(n<0?\"negative\":(n==0?\"zero\":\"pos\"));}}\n"},
]

# ---------------------------------------------------------------------------
# Experiment D: 40 Labeled Messages (20 Clean, 10 Typos, 10 Multi-Turn)
# ---------------------------------------------------------------------------

EXP_D_MESSAGES: list[dict[str, Any]] = [
    # --- 20 Clean Single-Turn ---
    {"id": "D_C01", "language": "python", "subset": "clean", "query": "Explain Python list slicing and indexing", "expected_subtopics": ["py-strings-slicing"]},
    {"id": "D_C02", "language": "python", "subset": "clean", "query": "How do Python dictionaries and hash lookups work?", "expected_subtopics": ["py-dictionaries-hash-lookups"]},
    {"id": "D_C03", "language": "python", "subset": "clean", "query": "Explain try except else finally in Python", "expected_subtopics": ["py-try-except-else-finally"]},
    {"id": "D_C04", "language": "python", "subset": "clean", "query": "How does file handling with context managers work in Python?", "expected_subtopics": ["py-file-io-with-context"]},
    {"id": "D_C05", "language": "python", "subset": "clean", "query": "Explain Python decorators and functools.wraps", "expected_subtopics": ["py-decorators-functools-wraps"]},
    {"id": "D_C06", "language": "python", "subset": "clean", "query": "How do asyncio coroutines work in Python?", "expected_subtopics": ["py-asyncio-coroutines"]},
    {"id": "D_C07", "language": "python", "subset": "clean", "query": "Explain shallow vs deep copy in Python", "expected_subtopics": ["py-shallow-vs-deep-copy"]},
    {"id": "D_C08", "language": "cpp", "subset": "clean", "query": "Explain pointer syntax and nullptr in C++", "expected_subtopics": ["cpp-pointer-syntax-nullptr"]},
    {"id": "D_C09", "language": "cpp", "subset": "clean", "query": "How does pass by value vs pass by reference work in C++?", "expected_subtopics": ["cpp-pass-by-value-vs-reference"]},
    {"id": "D_C10", "language": "cpp", "subset": "clean", "query": "Explain virtual functions, override, and vtables in C++", "expected_subtopics": ["cpp-virtual-override-vtables"]},
    {"id": "D_C11", "language": "cpp", "subset": "clean", "query": "How do C++ smart pointers like unique_ptr work?", "expected_subtopics": ["cpp-smart-pointers"]},
    {"id": "D_C12", "language": "cpp", "subset": "clean", "query": "Explain C++ file streams and fstream", "expected_subtopics": ["cpp-file-streams"]},
    {"id": "D_C13", "language": "cpp", "subset": "clean", "query": "How does std::vector work in C++?", "expected_subtopics": ["cpp-std-vector-dynamic"]},
    {"id": "D_C14", "language": "cpp", "subset": "clean", "query": "Explain C++ function templates", "expected_subtopics": ["cpp-function-templates"]},
    {"id": "D_C15", "language": "java", "subset": "clean", "query": "Explain Java String immutability and the string pool", "expected_subtopics": ["java-string-immutability-pool"]},
    {"id": "D_C16", "language": "java", "subset": "clean", "query": "How do Java abstract classes and interfaces differ?", "expected_subtopics": ["java-abstract-vs-interfaces"]},
    {"id": "D_C17", "language": "java", "subset": "clean", "query": "Explain ArrayList and LinkedList in Java", "expected_subtopics": ["java-list-arraylist-linkedlist"]},
    {"id": "D_C18", "language": "java", "subset": "clean", "query": "How does Java HashMap and TreeMap work?", "expected_subtopics": ["java-map-hashmap-treemap"]},
    {"id": "D_C19", "language": "java", "subset": "clean", "query": "Explain Java stream pipelines", "expected_subtopics": ["java-stream-pipelines"]},
    {"id": "D_C20", "language": "java", "subset": "clean", "query": "How does try-with-resources work in Java?", "expected_subtopics": ["java-try-with-resources-nio"]},
    # --- 10 Typo Messages (explicitly including vairables, poynters, recurson) ---
    {"id": "D_T01", "language": "python", "subset": "typo", "query": "explain vairables in python", "expected_subtopics": ["py-variables-dynamic-typing"]},
    {"id": "D_T02", "language": "cpp", "subset": "typo", "query": "how do poynters and nullptr work in cpp", "expected_subtopics": ["cpp-pointer-syntax-nullptr"]},
    {"id": "D_T03", "language": "python", "subset": "typo", "query": "teach me recurson in python", "expected_subtopics": ["py-recursion-call-stack"]},
    {"id": "D_T04", "language": "cpp", "subset": "typo", "query": "file handlign with fstream in cpp", "expected_subtopics": ["cpp-file-streams"]},
    {"id": "D_T05", "language": "cpp", "subset": "typo", "query": "funtion tempaltes in cpp", "expected_subtopics": ["cpp-function-templates"]},
    {"id": "D_T06", "language": "java", "subset": "typo", "query": "java hashamp and treemap", "expected_subtopics": ["java-map-hashmap-treemap"]},
    {"id": "D_T07", "language": "python", "subset": "typo", "query": "python decoratrs and functools", "expected_subtopics": ["py-decorators-functools-wraps"]},
    {"id": "D_T08", "language": "java", "subset": "typo", "query": "java constructrs and this chaining", "expected_subtopics": ["java-constructors-this-chaining"]},
    {"id": "D_T09", "language": "python", "subset": "typo", "query": "python dictinoaries and hash lookups", "expected_subtopics": ["py-dictionaries-hash-lookups"]},
    {"id": "D_T10", "language": "cpp", "subset": "typo", "query": "cpp smrat pointers unique_ptr", "expected_subtopics": ["cpp-smart-pointers"]},
    # --- 10 Multi-Turn Sequences (context + current message) ---
    {"id": "D_M01", "language": "cpp", "subset": "multi_turn",
     "recent_messages": ["Let's study C++ pointer syntax and nullptr"], "context_language": "cpp", "context_topic_slug": "cpp-pointers-and-memory",
     "query": "Can you give me a short example of that?", "expected_subtopics": ["cpp-pointer-syntax-nullptr"]},
    {"id": "D_M02", "language": "python", "subset": "multi_turn",
     "recent_messages": ["Explain Python recursion and the call stack"], "context_language": "python", "context_topic_slug": "python-functions",
     "query": "What happens when the base case is missing?", "expected_subtopics": ["py-recursion-call-stack"]},
    {"id": "D_M03", "language": "java", "subset": "multi_turn",
     "recent_messages": ["How does StringBuilder manipulation work in Java?"], "context_language": "java", "context_topic_slug": "java-arrays-strings",
     "query": "Why is it faster than concatenating in a loop?", "expected_subtopics": ["java-stringbuilder-manipulation"]},
    {"id": "D_M04", "language": "cpp", "subset": "multi_turn",
     "recent_messages": ["Explain move semantics in modern C++"], "context_language": "cpp", "context_topic_slug": "cpp-modern-memory",
     "query": "When should I use std::move on a local variable?", "expected_subtopics": ["cpp-move-semantics"]},
    {"id": "D_M05", "language": "python", "subset": "multi_turn",
     "recent_messages": ["How do Python list comprehensions work?"], "context_language": "python", "context_topic_slug": "python-list-comprehensions",
     "query": "Show me how to add an if filter to it.", "expected_subtopics": ["py-list-dict-set-comprehensions"]},
    {"id": "D_M06", "language": "java", "subset": "multi_turn",
     "recent_messages": ["Explain Java virtual threads and CompletableFuture"], "context_language": "java", "context_topic_slug": "java-concurrency-jvm",
     "query": "How do they scale compared to platform threads?", "expected_subtopics": ["java-virtual-threads-completablefuture"]},
    {"id": "D_M07", "language": "cpp", "subset": "multi_turn",
     "recent_messages": ["How does virtual override and vtables work in C++?"], "context_language": "cpp", "context_topic_slug": "cpp-inheritance",
     "query": "What is the runtime cost of that dispatch?", "expected_subtopics": ["cpp-virtual-override-vtables"]},
    {"id": "D_M08", "language": "python", "subset": "multi_turn",
     "recent_messages": ["Explain Python generators and yield"], "context_language": "python", "context_topic_slug": "python-list-comprehensions",
     "query": "Why does it pause state between calls?", "expected_subtopics": ["py-iterators-generators-yield"]},
    {"id": "D_M09", "language": "java", "subset": "multi_turn",
     "recent_messages": ["Explain Java checked vs unchecked exceptions"], "context_language": "java", "context_topic_slug": "java-exceptions-io",
     "query": "Which ones require a throws declaration?", "expected_subtopics": ["java-checked-vs-unchecked"]},
    {"id": "D_M10", "language": "python", "subset": "multi_turn",
     "recent_messages": ["How do Python tuples and unpacking work?"], "context_language": "python", "context_topic_slug": "python-data-structures",
     "query": "Can I use starred unpacking on the left side?", "expected_subtopics": ["py-tuples-unpacking"]},
]

# ---------------------------------------------------------------------------
# Experiment E: 6 Synthetic Weakness Lab Profiles
# ---------------------------------------------------------------------------

EXP_E_PROFILES: list[dict[str, Any]] = [
    {
        "id": "E_01",
        "profile": "untouched",
        "expected_has_sufficient_data": False,
        "expected_empty_reason": "no_activity_yet",
        "expected_practice_mode": "mcq",
        "expected_gap_types": [],
    },
    {
        "id": "E_02",
        "profile": "mastered",
        "expected_has_sufficient_data": False,
        "expected_empty_reason": "all_touched_topics_strong",
        "expected_practice_mode": "mcq",
        "expected_gap_types": [],
    },
    {
        "id": "E_03",
        "profile": "coding_gap",
        "expected_has_sufficient_data": True,
        "expected_empty_reason": None,
        "expected_practice_mode": "coding",
        "expected_gap_types": ["coding_gap"],
    },
    {
        "id": "E_04",
        "profile": "mcq_gap",
        "expected_has_sufficient_data": True,
        "expected_empty_reason": None,
        "expected_practice_mode": "mcq",
        "expected_gap_types": ["mcq_gap"],
    },
    {
        "id": "E_05",
        "profile": "theory_gap",
        "expected_has_sufficient_data": True,
        "expected_empty_reason": None,
        "expected_practice_mode": "mcq",
        "expected_gap_types": ["theory_gap"],
    },
    {
        "id": "E_06",
        "profile": "mixed",
        "expected_has_sufficient_data": True,
        "expected_empty_reason": None,
        "expected_practice_mode": "coding",
        "expected_gap_types": ["coding_gap", "mcq_gap"],
    },
]

# ---------------------------------------------------------------------------
# Experiment F: 10 Tutor Streaming Prompts & 10 MCQ Verification Topics
# ---------------------------------------------------------------------------

EXP_F_TUTOR_PROMPTS: list[dict[str, str]] = [
    {"id": "F_T01", "language": "python", "prompt": "Briefly explain Python list slicing in 2 sentences."},
    {"id": "F_T02", "language": "cpp", "prompt": "Briefly explain pass by reference in C++ in 2 sentences."},
    {"id": "F_T03", "language": "java", "prompt": "Briefly explain Java String immutability in 2 sentences."},
    {"id": "F_T04", "language": "python", "prompt": "Briefly explain Python dictionaries vs sets in 2 sentences."},
    {"id": "F_T05", "language": "cpp", "prompt": "Briefly explain nullptr in C++ in 2 sentences."},
    {"id": "F_T06", "language": "java", "prompt": "Briefly explain ArrayList vs LinkedList in Java in 2 sentences."},
    {"id": "F_T07", "language": "python", "prompt": "Briefly explain Python try-except-finally in 2 sentences."},
    {"id": "F_T08", "language": "cpp", "prompt": "Briefly explain C++ range-based for loops in 2 sentences."},
    {"id": "F_T09", "language": "java", "prompt": "Briefly explain Java try-with-resources in 2 sentences."},
    {"id": "F_T10", "language": "python", "prompt": "Briefly explain Python generators and yield in 2 sentences."},
]

EXP_F_MCQ_TOPICS: list[dict[str, str]] = [
    {"id": "F_M01", "language": "cpp", "topic_title": "C++ Loops"},
    {"id": "F_M02", "language": "cpp", "topic_title": "C++ Functions"},
    {"id": "F_M03", "language": "cpp", "topic_title": "C++ Pointers & Memory"},
    {"id": "F_M04", "language": "python", "topic_title": "Python Loops"},
    {"id": "F_M05", "language": "python", "topic_title": "Python Functions"},
    {"id": "F_M06", "language": "python", "topic_title": "Python Data Structures"},
    {"id": "F_M07", "language": "python", "topic_title": "Python List Comprehensions"},
    {"id": "F_M08", "language": "java", "topic_title": "Java Loops"},
    {"id": "F_M09", "language": "java", "topic_title": "Java Arrays & Strings"},
    {"id": "F_M10", "language": "java", "topic_title": "Java OOP Basics"},
]
