package io.github.googleunofficial.gemini;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Small private JSON codec so no external library's models leak into the public API. */
final class Json {
    private Json() {}

    static Object parse(String source) {
        try {
            Parser parser = new Parser(source);
            Object result = parser.value();
            parser.whitespace();
            if (!parser.end()) throw parser.error("Unexpected trailing content");
            return result;
        } catch (GeminiDecodingException error) {
            throw error;
        } catch (RuntimeException error) {
            throw new GeminiDecodingException("Server returned malformed JSON", error);
        }
    }

    static String stringify(Object value) {
        StringBuilder result = new StringBuilder();
        write(value, result);
        return result.toString();
    }

    private static void write(Object value, StringBuilder output) {
        if (value == null) {
            output.append("null");
        } else if (value instanceof String text) {
            string(text, output);
        } else if (value instanceof Boolean || value instanceof Number) {
            output.append(value);
        } else if (value instanceof Map<?, ?> map) {
            output.append('{');
            boolean first = true;
            for (Map.Entry<?, ?> entry : map.entrySet()) {
                if (!(entry.getKey() instanceof String key)) {
                    throw new IllegalArgumentException("JSON object keys must be strings");
                }
                if (!first) output.append(',');
                first = false;
                string(key, output);
                output.append(':');
                write(entry.getValue(), output);
            }
            output.append('}');
        } else if (value instanceof Iterable<?> values) {
            output.append('[');
            boolean first = true;
            for (Object item : values) {
                if (!first) output.append(',');
                first = false;
                write(item, output);
            }
            output.append(']');
        } else {
            throw new IllegalArgumentException("Unsupported JSON value: " + value.getClass());
        }
    }

    private static void string(String value, StringBuilder output) {
        output.append('"');
        for (int index = 0; index < value.length(); index++) {
            char character = value.charAt(index);
            switch (character) {
                case '"' -> output.append("\\\"");
                case '\\' -> output.append("\\\\");
                case '\b' -> output.append("\\b");
                case '\f' -> output.append("\\f");
                case '\n' -> output.append("\\n");
                case '\r' -> output.append("\\r");
                case '\t' -> output.append("\\t");
                default -> {
                    if (character < 0x20) {
                        output.append(String.format("\\u%04x", (int) character));
                    } else {
                        output.append(character);
                    }
                }
            }
        }
        output.append('"');
    }

    private static final class Parser {
        private final String source;
        private int index;

        private Parser(String source) {
            this.source = source;
        }

        private Object value() {
            whitespace();
            if (end()) throw error("Expected a value");
            return switch (source.charAt(index)) {
                case '{' -> object();
                case '[' -> array();
                case '"' -> string();
                case 't' -> literal("true", Boolean.TRUE);
                case 'f' -> literal("false", Boolean.FALSE);
                case 'n' -> literal("null", null);
                default -> number();
            };
        }

        private Map<String, Object> object() {
            index++;
            Map<String, Object> result = new LinkedHashMap<>();
            whitespace();
            if (consume('}')) return result;
            while (true) {
                whitespace();
                if (end() || source.charAt(index) != '"') throw error("Expected object key");
                String key = string();
                whitespace();
                require(':');
                result.put(key, value());
                whitespace();
                if (consume('}')) return result;
                require(',');
            }
        }

        private List<Object> array() {
            index++;
            List<Object> result = new ArrayList<>();
            whitespace();
            if (consume(']')) return result;
            while (true) {
                result.add(value());
                whitespace();
                if (consume(']')) return result;
                require(',');
            }
        }

        private String string() {
            require('"');
            StringBuilder result = new StringBuilder();
            while (!end()) {
                char character = source.charAt(index++);
                if (character == '"') return result.toString();
                if (character != '\\') {
                    result.append(character);
                    continue;
                }
                if (end()) throw error("Incomplete string escape");
                char escaped = source.charAt(index++);
                switch (escaped) {
                    case '"', '\\', '/' -> result.append(escaped);
                    case 'b' -> result.append('\b');
                    case 'f' -> result.append('\f');
                    case 'n' -> result.append('\n');
                    case 'r' -> result.append('\r');
                    case 't' -> result.append('\t');
                    case 'u' -> result.append(unicode());
                    default -> throw error("Unsupported string escape");
                }
            }
            throw error("Unterminated string");
        }

        private char unicode() {
            if (index + 4 > source.length()) throw error("Incomplete unicode escape");
            String digits = source.substring(index, index + 4);
            index += 4;
            try {
                return (char) Integer.parseInt(digits, 16);
            } catch (NumberFormatException error) {
                throw error("Invalid unicode escape");
            }
        }

        private Object number() {
            int start = index;
            if (consume('-')) {}
            digits();
            boolean decimal = false;
            if (consume('.')) {
                decimal = true;
                digits();
            }
            if (!end() && (source.charAt(index) == 'e' || source.charAt(index) == 'E')) {
                decimal = true;
                index++;
                if (!end() && (source.charAt(index) == '+' || source.charAt(index) == '-')) index++;
                digits();
            }
            String value = source.substring(start, index);
            try {
                if (decimal) {
                    return Double.parseDouble(value);
                }
                return Long.parseLong(value);
            } catch (NumberFormatException error) {
                throw error("Invalid number");
            }
        }

        private void digits() {
            int start = index;
            while (!end() && Character.isDigit(source.charAt(index))) index++;
            if (index == start) throw error("Expected digits");
        }

        private Object literal(String expected, Object value) {
            if (!source.startsWith(expected, index)) throw error("Invalid literal");
            index += expected.length();
            return value;
        }

        private void whitespace() {
            while (!end() && Character.isWhitespace(source.charAt(index))) index++;
        }

        private boolean consume(char expected) {
            if (!end() && source.charAt(index) == expected) {
                index++;
                return true;
            }
            return false;
        }

        private void require(char expected) {
            if (!consume(expected)) throw error("Expected '" + expected + "'");
        }

        private boolean end() {
            return index >= source.length();
        }

        private GeminiDecodingException error(String message) {
            return new GeminiDecodingException(message + " at character " + index);
        }
    }
}
