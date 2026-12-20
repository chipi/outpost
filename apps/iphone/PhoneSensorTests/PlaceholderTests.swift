import XCTest
@testable import PhoneSensor

final class AppIdentityTests: XCTestCase {
    func testPreferredPortIsInRange() {
        XCTAssertGreaterThan(AppIdentity.preferredPort, 1024)
    }
}
