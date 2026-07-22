package io.github.googleunofficial.gemini.kotlin

private typealias JsonObject = Map<String, Any?>

internal object Json {
    fun parse(source: String): Any? {
        val parser = Parser(source)
        val result = parser.value()
        parser.whitespace()
        if (!parser.end()) throw parser.error("Unexpected trailing content")
        return result
    }

    fun stringify(value: Any?): String = buildString { write(value, this) }

    private fun write(value: Any?, output: StringBuilder) {
        when (value) {
            null -> output.append("null")
            is String -> string(value, output)
            is Boolean, is Number -> output.append(value)
            is Map<*, *> -> {
                output.append('{')
                value.entries.forEachIndexed { index, entry ->
                    if (index > 0) output.append(',')
                    val key = entry.key as? String
                        ?: throw IllegalArgumentException("JSON object keys must be strings")
                    string(key, output)
                    output.append(':')
                    write(entry.value, output)
                }
                output.append('}')
            }
            is Iterable<*> -> {
                output.append('[')
                value.forEachIndexed { index, item ->
                    if (index > 0) output.append(',')
                    write(item, output)
                }
                output.append(']')
            }
            else -> throw IllegalArgumentException("Unsupported JSON value: ${value::class}")
        }
    }

    private fun string(value: String, output: StringBuilder) {
        output.append('"')
        value.forEach { character ->
            when (character) {
                '"' -> output.append("\\\"")
                '\\' -> output.append("\\\\")
                '\b' -> output.append("\\b")
                '\u000C' -> output.append("\\f")
                '\n' -> output.append("\\n")
                '\r' -> output.append("\\r")
                '\t' -> output.append("\\t")
                else -> if (character.code < 0x20) {
                    output.append("\\u%04x".format(character.code))
                } else {
                    output.append(character)
                }
            }
        }
        output.append('"')
    }

    private class Parser(private val source: String) {
        private var index: Int = 0

        fun value(): Any? {
            whitespace()
            if (end()) throw error("Expected a value")
            return when (source[index]) {
                '{' -> objectValue()
                '[' -> arrayValue()
                '"' -> stringValue()
                't' -> literal("true", true)
                'f' -> literal("false", false)
                'n' -> literal("null", null)
                else -> numberValue()
            }
        }

        private fun objectValue(): JsonObject {
            index++
            val result = linkedMapOf<String, Any?>()
            whitespace()
            if (consume('}')) return result
            while (true) {
                whitespace()
                if (end() || source[index] != '"') throw error("Expected object key")
                val key = stringValue()
                whitespace()
                requireCharacter(':')
                result[key] = value()
                whitespace()
                if (consume('}')) return result
                requireCharacter(',')
            }
        }

        private fun arrayValue(): List<Any?> {
            index++
            val result = mutableListOf<Any?>()
            whitespace()
            if (consume(']')) return result
            while (true) {
                result += value()
                whitespace()
                if (consume(']')) return result
                requireCharacter(',')
            }
        }

        private fun stringValue(): String = buildString {
            requireCharacter('"')
            while (!end()) {
                val character = source[index++]
                if (character == '"') return@buildString
                if (character != '\\') {
                    append(character)
                    continue
                }
                if (end()) throw error("Incomplete string escape")
                when (val escaped = source[index++]) {
                    '"', '\\', '/' -> append(escaped)
                    'b' -> append('\b')
                    'f' -> append('\u000C')
                    'n' -> append('\n')
                    'r' -> append('\r')
                    't' -> append('\t')
                    'u' -> append(unicode())
                    else -> throw error("Unsupported string escape")
                }
            }
            throw error("Unterminated string")
        }

        private fun unicode(): Char {
            if (index + 4 > source.length) throw error("Incomplete unicode escape")
            val digits = source.substring(index, index + 4)
            index += 4
            return digits.toIntOrNull(16)?.toChar() ?: throw error("Invalid unicode escape")
        }

        private fun numberValue(): Number {
            val start = index
            consume('-')
            digits()
            var decimal = false
            if (consume('.')) {
                decimal = true
                digits()
            }
            if (!end() && source[index] in "eE") {
                decimal = true
                index++
                if (!end() && source[index] in "+-") index++
                digits()
            }
            val raw = source.substring(start, index)
            return if (decimal) {
                raw.toDoubleOrNull() ?: throw error("Invalid number")
            } else {
                raw.toLongOrNull() ?: throw error("Invalid number")
            }
        }

        private fun digits() {
            val start = index
            while (!end() && source[index].isDigit()) index++
            if (index == start) throw error("Expected digits")
        }

        private fun literal(expected: String, value: Any?): Any? {
            if (!source.startsWith(expected, index)) throw error("Invalid literal")
            index += expected.length
            return value
        }

        fun whitespace() {
            while (!end() && source[index].isWhitespace()) index++
        }

        private fun consume(expected: Char): Boolean {
            if (!end() && source[index] == expected) {
                index++
                return true
            }
            return false
        }

        private fun requireCharacter(expected: Char) {
            if (!consume(expected)) throw error("Expected '$expected'")
        }

        fun end(): Boolean = index >= source.length

        fun error(message: String): GeminiDecodingException =
            GeminiDecodingException("$message at character $index")
    }
}
