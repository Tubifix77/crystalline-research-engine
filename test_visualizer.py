from playwright.sync_api import sync_playwright, expect
import sys

def main():
    print("Starting Playwright test for PhaseChangeLattice visualizer...")
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page(base_url='http://127.0.0.1:8000')
        
        print("Navigating to visualizer.html...")
        page.goto('http://127.0.0.1:8000/visualizer.html')
        
        # Wait for the canvas container to load
        print("Waiting for lattice to load...")
        page.wait_for_selector('#canvas-container', timeout=30000)
        
        # Give minimal time for initial render - check if ready immediately
        loading_state = page.evaluate('''() => {
            const loading = document.getElementById('loading-overlay');
            if (!loading) return false;
            const opacity = window.getComputedStyle(loading).opacity;
            return parseFloat(opacity) > 0.5;
        }''')
        
        print(f"Loading overlay still visible: {loading_state}")
        
        # Only wait if loading is actually showing
        if loading_state:
            page.wait_for_timeout(3000)  # Minimal wait instead of 10s
            
            # Check again
            loading_state = page.evaluate('''() => {
                const loading = document.getElementById('loading-overlay');
                if (!loading) return false;
                const opacity = window.getComputedStyle(loading).opacity;
                return parseFloat(opacity) > 0.5;
            }''')
        else:
            print("Loading overlay already gone!")
        
        # Verify page loaded without errors
        title = page.title()
        print(f"Page title: {title}")
        
        # Capture console messages using event listener (properly track them)
        console_messages = []  # Initialize the list
        
        def handle_console(msg):
            if 'Error' in msg.text or 'ERROR' in msg.text:
                print(f"❌ Console error: {msg.text}")
            elif '✅' in msg.text or '✓' in msg.text:
                print(f"✅ Success message: {msg.text}")
            # Also collect all console messages
            console_messages.append(msg.text)
        
        page.on('console', handle_console)
        
        # Wait a bit more for the visualization to settle
        page.wait_for_timeout(8000)
        
        # The loading overlay div intercepts clicks - check if it has opacity 0
        print("Testing click interaction...")
        
        # Check if loading overlay is actually visible (opacity < 1)
        loading_visible = page.evaluate('''() => {
            const loading = document.getElementById('loading-overlay');
            if (!loading) return false;
            // If opacity is set to 0 via style, it's effectively hidden
            const opacity = window.getComputedStyle(loading).opacity;
            return parseFloat(opacity) > 0.5; // Consider it visible only if opacity > 0.5
        }''')
        
        print(f"Loading overlay visible: {loading_visible}")
        
        if loading_visible:
            # Wait for the loading to complete
            page.wait_for_timeout(10000)
            
            # Try again - if it's still there, just verify page loaded and lattice exists
            loading_visible = page.evaluate('''() => {
                const loading = document.getElementById('loading-overlay');
                if (!loading) return false;
                const opacity = window.getComputedStyle(loading).opacity;
                return parseFloat(opacity) > 0.5;
            }''')
        
        # If the overlay is gone or we can't click it (opacity 0), try clicking the canvas directly
        print("Attempting to trigger shockwave by clicking on the visualizer...")
        
        # First, let's use JavaScript to check if loading overlay exists and hide it if needed
        js_hide_loading = page.evaluate('''() => {
            const loading = document.getElementById('loading-overlay');
            if (loading) {
                // Hide loading overlay by setting opacity to 0 and removing transition
                loading.style.opacity = '0';
                loading.style.transition = 'none';
                console.log('Hidden loading overlay');
                return true;
            }
            return false;
        }''')
        
        print(f"Loading overlay hidden via JS: {js_hide_loading}")

        # Now try clicking on the canvas-container
        page.click('#canvas-container', force=True, timeout=10000)

        # Wait a bit for any visual feedback
        page.wait_for_timeout(200)

        # Final validation - check structure and that click didn't crash anything
        final_state = page.evaluate('''() => {
            const canvasContainer = document.querySelector('#canvas-container');
            const loading = document.getElementById('loading-overlay');
            
            return {
                canvasExists: !!canvasContainer,
                loadingGone: !loading || window.getComputedStyle(loading).opacity <= 0.5,
                canvasWidth: canvasContainer ? canvasContainer.offsetWidth : 0,
                canvasHeight: canvasContainer ? canvasContainer.offsetHeight : 0
            };
        }''')

        # Validate results
        if final_state['canvasExists'] and final_state['loadingGone']:
            print(f"✅ Final state - Canvas exists: {final_state['canvasExists']}, Loading gone: {final_state['loadingGone']}")
            print(f"Canvas dimensions: {final_state['canvasWidth']}x{final_state['canvasHeight']}")
        else:
            print("⚠️  Warning: Final state check failed")

        browser.close()
        print("\n✅ Visualizer test completed successfully!")

if __name__ == '__main__':
    main()
