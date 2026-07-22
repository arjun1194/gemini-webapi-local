package io.github.googleunofficial.gemini;

import java.util.Arrays;
import java.util.Objects;

/** Repository-owned original-file resource declarations. */
public final class FileModels {
    private FileModels() {}

    public enum FileStatus {
        UPLOADING("uploading"), PROCESSING("processing"), READY("ready"), FAILED("failed");

        private final String wireValue;

        FileStatus(String wireValue) {
            this.wireValue = wireValue;
        }

        static FileStatus fromWire(String value) {
            for (FileStatus item : values()) {
                if (item.wireValue.equals(value)) return item;
            }
            throw new GeminiDecodingException("Unsupported file status: " + value);
        }
    }

    public static final class UploadFile {
        private final byte[] data;
        private final String filename;
        private final String mimeType;
        private final boolean reusable;

        public UploadFile(byte[] data, String filename, String mimeType, boolean reusable) {
            this.data = Arrays.copyOf(Objects.requireNonNull(data), data.length);
            this.filename = Objects.requireNonNull(filename);
            this.mimeType = Objects.requireNonNull(mimeType);
            this.reusable = reusable;
        }

        public byte[] data() {
            return Arrays.copyOf(data, data.length);
        }

        public String filename() {
            return filename;
        }

        public String mimeType() {
            return mimeType;
        }

        public boolean reusable() {
            return reusable;
        }
    }

    public record FileResource(
            String id,
            String filename,
            String mimeType,
            long size,
            FileStatus status,
            long createdAt,
            long expiresAt,
            boolean reusable,
            String failureReason,
            boolean deleted) {}
}
