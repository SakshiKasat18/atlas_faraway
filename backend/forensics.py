import cv2
import numpy as np
from PIL import Image, ImageChops, ImageEnhance

def detect_ela(image_path, scale=15):
    """
    Error Level Analysis (ELA) to detect photo tampering.
    Tampered areas will show up as bright spots in the ELA map.
    """
    tmp_path = "backend/temp_ela.jpg"
    
    # Load original
    orig = Image.open(image_path).convert('RGB')
    
    # Save as JPEG with 90% quality
    orig.save(tmp_path, 'JPEG', quality=90)
    tmp = Image.open(tmp_path)
    
    # Calculate absolute difference
    ela = ImageChops.difference(orig, tmp)
    
    # Enhance the difference to make it visible
    extrema = ela.getextrema()
    max_diff = max([ex[1] for ex in extrema])
    if max_diff == 0:
        max_diff = 1
    
    scale_factor = 255.0 / max_diff
    ela = ImageEnhance.Brightness(ela).enhance(scale_factor)
    
    return ela

def test_forensics():
    print("Testing TruthLens Forensics (ELA)...")
    try:
        # Create a dummy image
        img = np.zeros((400, 400, 3), dtype=np.uint8)
        cv2.rectangle(img, (50, 50), (150, 150), (255, 255, 255), -1)
        cv2.imwrite("backend/test_img.jpg", img)
        
        # Run ELA
        ela_img = detect_ela("backend/test_img.jpg")
        print("ELA calculation successful.")
        return True
    except Exception as e:
        print(f"Forensics Test Failed: {e}")
        return False

if __name__ == "__main__":
    test_forensics()
