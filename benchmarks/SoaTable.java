public class SoaTable {
    public static void main(String[] args) {
        int n = 10_000_000;
        long[] temp = new long[n];
        long[] limit = new long[n];

        for (int i = 0; i < n; i++) {
            temp[i] = (long) i * 2L;
            limit[i] = 15_000_000L;
        }

        long alarms = 0;
        for (int i = 0; i < n; i++) {
            if (temp[i] > limit[i]) {
                alarms++;
            }
        }

        System.exit((int) (alarms & 0xFF));
    }
}
