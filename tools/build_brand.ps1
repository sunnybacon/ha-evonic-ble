# Package the independent fireplace icon and typeset the integration name.
param(
  [Parameter(Mandatory=$true)][string]$IconSource,
  [Parameter(Mandatory=$true)][string]$OutputDirectory
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$out = (New-Item -ItemType Directory -Force -Path $OutputDirectory).FullName
$source = [Drawing.Bitmap]::new((Resolve-Path $IconSource).Path)
try {
  foreach ($size in 256,512) {
    $suffix = if ($size -eq 512) { '@2x' } else { '' }
    $font = [Drawing.Font]::new('Segoe UI', $size * 0.56, [Drawing.FontStyle]::Bold, [Drawing.GraphicsUnit]::Pixel)
    $brush = [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml('#DC650E'))
    $icon = [Drawing.Bitmap]::new($size, $size)
    $g = [Drawing.Graphics]::FromImage($icon)
    try {
      $g.InterpolationMode = 'HighQualityBicubic'
      $g.PixelOffsetMode = 'HighQuality'
      $g.DrawImage($source, 0, 0, $size, $size)
      $icon.Save((Join-Path $out "icon$suffix.png"), [Drawing.Imaging.ImageFormat]::Png)
      $label = 'Evonic BLE'
      $bounds = $g.MeasureString($label, $font)
      $logo = [Drawing.Bitmap]::new([int]($size * 1.06 + $bounds.Width), $size)
      $canvas = [Drawing.Graphics]::FromImage($logo)
      try {
        $canvas.TextRenderingHint = 'AntiAliasGridFit'
        $canvas.DrawImageUnscaled($icon, 0, 0)
        $canvas.DrawString($label, $font, $brush, [single]($size * 1.06), [single](($size - $bounds.Height) / 2))
        $logo.Save((Join-Path $out "logo$suffix.png"), [Drawing.Imaging.ImageFormat]::Png)
      } finally {
        $canvas.Dispose()
        $logo.Dispose()
      }
    } finally {
      $g.Dispose()
      $icon.Dispose()
      $brush.Dispose()
      $font.Dispose()
    }
  }
} finally {
  $source.Dispose()
}
