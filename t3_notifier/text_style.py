_MONOSPACE_UPPER_A = ord("𝙰")
_MONOSPACE_LOWER_A = ord("𝚊")
_MONOSPACE_DIGIT_ZERO = ord("𝟶")


def unicode_monospace(text: str) -> str:
    chars = []
    for char in text:
        if "A" <= char <= "Z":
            chars.append(chr(_MONOSPACE_UPPER_A + ord(char) - ord("A")))
        elif "a" <= char <= "z":
            chars.append(chr(_MONOSPACE_LOWER_A + ord(char) - ord("a")))
        elif "0" <= char <= "9":
            chars.append(chr(_MONOSPACE_DIGIT_ZERO + ord(char) - ord("0")))
        else:
            chars.append(char)
    return "".join(chars)
