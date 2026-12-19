import java.io.FileInputStream;
import java.io.FileOutputStream;

public class FileIo {
    public static void main(String[] args) throws Exception {
        byte[] line = "STRATA_BENCHMARK_LINE_012345678\n".getBytes();
        try (FileOutputStream fos = new FileOutputStream("/tmp/strata_bench_a.txt")) {
            for (int i = 0; i < 50_000; i++) {
                fos.write(line);
            }
        }
        long total = 0;
        byte[] buf = new byte[4096];
        try (FileInputStream fis = new FileInputStream("/tmp/strata_bench_a.txt");
             FileOutputStream fos = new FileOutputStream("/tmp/strata_bench_b.txt")) {
            int n;
            while ((n = fis.read(buf)) > 0) {
                total += n;
                fos.write(buf, 0, n);
            }
        }
        System.exit((int) (total & 0xFF));
    }
}
