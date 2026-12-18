import java.awt.AlphaComposite;
import java.awt.Color;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import javax.imageio.ImageIO;

/**
 * Crop the supplied white-on-black orbital mark and generate Android PNG resources.
 * Uses only Java's standard ImageIO/AWT APIs; run from any directory with:
 *   java /path/to/repo/scripts/generate_android_brand_assets.java
 */
public class generate_android_brand_assets {
    private static final int THRESHOLD = 190;
    private static final int ARTWORK_SIZE = 512;

    public static void main(String[] args) throws Exception {
        System.setProperty("java.awt.headless", "true");
        Path script = Path.of(generate_android_brand_assets.class.getProtectionDomain()
                .getCodeSource().getLocation().toURI()).toAbsolutePath();
        Path root = script.getParent().getParent();
        Path logoDir = root.resolve("logo");
        Path source;
        try (var candidates = Files.list(logoDir)) {
            source = candidates
                    .filter(path -> path.getFileName().toString().toLowerCase().endsWith(".png"))
                    .filter(path -> !path.getFileName().toString().startsWith("autonomousml_orbit_"))
                    .min(Comparator.comparing(path -> path.getFileName().toString()))
                    .orElseThrow(() -> new IOException("No source PNG found in " + logoDir));
        }

        BufferedImage input = ImageIO.read(source.toFile());
        if (input == null) throw new IOException("Could not read source image: " + source);
        Bounds bounds = findWhiteMark(input);
        int markWidth = bounds.maxX - bounds.minX + 1;
        int markHeight = bounds.maxY - bounds.minY + 1;
        int side = (int) Math.ceil(Math.max(markWidth, markHeight) * 1.18);
        int centerX = (bounds.minX + bounds.maxX + 1) / 2;
        int centerY = (bounds.minY + bounds.maxY + 1) / 2;
        int x = centerX - side / 2;
        int y = centerY - side / 2;

        BufferedImage crop = new BufferedImage(side, side, BufferedImage.TYPE_INT_RGB);
        Graphics2D cropGraphics = crop.createGraphics();
        cropGraphics.setColor(Color.BLACK);
        cropGraphics.fillRect(0, 0, side, side);
        cropGraphics.drawImage(input, -x, -y, null);
        cropGraphics.dispose();
        writePng(crop, logoDir.resolve("autonomousml_orbit_cropped.png"));

        BufferedImage alpha = alphaArtwork(crop, ARTWORK_SIZE);
        Path drawableNodpi = root.resolve("android/app/src/main/res/drawable-nodpi");
        writePng(recolor(alpha, Color.BLACK), drawableNodpi.resolve("brand_orbit_black.png"));
        writePng(recolor(alpha, Color.WHITE), drawableNodpi.resolve("brand_orbit_white.png"));
        writePng(launcherIcon(alpha, 192), drawableNodpi.resolve("brand_orbit_notification_large.png"));
        writePng(safeForeground(alpha, 432), drawableNodpi.resolve("ic_launcher_foreground.png"));
        writePng(safeForeground(alpha, 432), drawableNodpi.resolve("ic_launcher_monochrome.png"));

        int[] sizes = {48, 72, 96, 144, 192};
        String[] densities = {"mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"};
        for (int i = 0; i < sizes.length; i++) {
            Path mipmap = root.resolve("android/app/src/main/res/mipmap-" + densities[i]);
            BufferedImage legacy = launcherIcon(alpha, sizes[i]);
            writePng(legacy, mipmap.resolve("ic_launcher.png"));
            writePng(legacy, mipmap.resolve("ic_launcher_round.png"));
        }

        System.out.printf("Source: %s (%d x %d)%n", source, input.getWidth(), input.getHeight());
        System.out.printf("Detected orbital mark: x=%d..%d, y=%d..%d; square crop=%d%n",
                bounds.minX, bounds.maxX, bounds.minY, bounds.maxY, side);
        System.out.println("Generated cropped source, transparent mark variants, notification large icon, safe adaptive foreground, and legacy mipmaps.");
    }

    private static Bounds findWhiteMark(BufferedImage image) throws IOException {
        int minX = image.getWidth(), minY = image.getHeight(), maxX = -1, maxY = -1;
        for (int y = 0; y < image.getHeight(); y++) {
            for (int x = 0; x < image.getWidth(); x++) {
                Color color = new Color(image.getRGB(x, y));
                if (color.getRed() >= THRESHOLD && color.getGreen() >= THRESHOLD && color.getBlue() >= THRESHOLD) {
                    minX = Math.min(minX, x); minY = Math.min(minY, y);
                    maxX = Math.max(maxX, x); maxY = Math.max(maxY, y);
                }
            }
        }
        if (maxX < minX || maxY < minY) throw new IOException("No bright orbital curves found in source image.");
        return new Bounds(minX, minY, maxX, maxY);
    }

    private static BufferedImage alphaArtwork(BufferedImage crop, int size) {
        BufferedImage resized = new BufferedImage(size, size, BufferedImage.TYPE_INT_ARGB);
        Graphics2D graphics = resized.createGraphics();
        graphics.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BICUBIC);
        graphics.drawImage(crop, 0, 0, size, size, null);
        graphics.dispose();
        for (int y = 0; y < size; y++) for (int x = 0; x < size; x++) {
            Color color = new Color(resized.getRGB(x, y), true);
            int brightness = (color.getRed() + color.getGreen() + color.getBlue()) / 3;
            int a = Math.max(0, Math.min(255, (brightness - 8) * 255 / 247));
            resized.setRGB(x, y, (a << 24) | 0x00FFFFFF);
        }
        return resized;
    }

    private static BufferedImage recolor(BufferedImage alpha, Color color) {
        BufferedImage result = new BufferedImage(alpha.getWidth(), alpha.getHeight(), BufferedImage.TYPE_INT_ARGB);
        for (int y = 0; y < alpha.getHeight(); y++) for (int x = 0; x < alpha.getWidth(); x++) {
            int a = (alpha.getRGB(x, y) >>> 24) & 0xFF;
            result.setRGB(x, y, (a << 24) | (color.getRed() << 16) | (color.getGreen() << 8) | color.getBlue());
        }
        return result;
    }

    private static BufferedImage safeForeground(BufferedImage alpha, int size) {
        BufferedImage result = new BufferedImage(size, size, BufferedImage.TYPE_INT_ARGB);
        Graphics2D graphics = result.createGraphics();
        graphics.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BICUBIC);
        int markSize = Math.round(size * 0.78f);
        int start = (size - markSize) / 2;
        graphics.drawImage(alpha, start, start, start + markSize, start + markSize,
                0, 0, alpha.getWidth(), alpha.getHeight(), null);
        graphics.dispose();
        return result;
    }

    private static BufferedImage launcherIcon(BufferedImage alpha, int size) {
        BufferedImage result = new BufferedImage(size, size, BufferedImage.TYPE_INT_RGB);
        Graphics2D graphics = result.createGraphics();
        graphics.setColor(new Color(0x17, 0x17, 0x17));
        graphics.fillRect(0, 0, size, size);
        graphics.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BICUBIC);
        int markSize = Math.round(size * 0.78f);
        int start = (size - markSize) / 2;
        graphics.drawImage(recolor(alpha, Color.WHITE), start, start, start + markSize, start + markSize,
                0, 0, alpha.getWidth(), alpha.getHeight(), null);
        graphics.dispose();
        return result;
    }

    private static void writePng(BufferedImage image, Path path) throws IOException {
        Files.createDirectories(path.getParent());
        ImageIO.write(image, "png", path.toFile());
    }

    private record Bounds(int minX, int minY, int maxX, int maxY) {}
}
